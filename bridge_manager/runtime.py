"""Foreground-process lifecycle primitives for the desktop manager and CLI."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import tempfile
import threading
from ctypes import wintypes
from pathlib import Path
from typing import IO, Any

from bridge_manager.config import AppConfig
from bridge_manager.credentials import read_runtime_key
from bridge_manager.environment import sanitized_environment
from bridge_manager.profile import write_profile

_PROCESS_STATE_FILE = "tunnel-process.json"
_STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SYNCHRONIZE = 0x00100000


def _process_state_path(app_directory: Path) -> Path:
    return app_directory / _PROCESS_STATE_FILE


def _write_state_file(app_directory: Path, payload: dict[str, Any]) -> None:
    """Atomically write non-secret process metadata; failure must not block startup."""
    temporary: Path | None = None
    try:
        app_directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=app_directory,
            prefix=".tunnel-process-", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle)
        os.replace(temporary, _process_state_path(app_directory))
    except (OSError, TypeError, ValueError):
        # The tunnel remains usable even if status metadata cannot be persisted.
        return
    finally:
        if temporary:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _windows_process_identity(pid: int) -> dict[str, Any] | None:
    """Read process creation time and image path using documented Win32 APIs."""
    if os.name != "nt":
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION | _SYNCHRONIZE, False, int(pid)
    )
    if not handle:
        return {"unavailable_error": ctypes.get_last_error()}
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return {"unavailable_error": ctypes.get_last_error()}
        if exit_code.value != _STILL_ACTIVE:
            return None

        created = wintypes.FILETIME()
        exited = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        if not kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited),
            ctypes.byref(kernel), ctypes.byref(user),
        ):
            return {"unavailable_error": ctypes.get_last_error()}
        creation_time = (created.dwHighDateTime << 32) | created.dwLowDateTime

        buffer = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(buffer))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            return {"unavailable_error": ctypes.get_last_error()}
        return {"creation_time": creation_time, "executable": buffer.value}
    finally:
        kernel32.CloseHandle(handle)


def _write_process_state(app_directory: Path, process: subprocess.Popen, executable: str) -> None:
    """Persist a process identity that can be checked safely by another process."""
    if os.name != "nt":
        return
    pid = getattr(process, "pid", None)
    if not isinstance(pid, int):
        return
    state_path = _process_state_path(app_directory)
    try:
        state_path.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        identity = _windows_process_identity(pid)
    except (OSError, AttributeError, ctypes.ArgumentError):
        identity = None
    if not identity or "creation_time" not in identity:
        _write_state_file(app_directory, {
            "state": "unknown",
            "pid": pid,
            "detail": "Windows could not capture a verifiable process identity.",
        })
        return
    try:
        resolved_executable = str(Path(executable).resolve())
    except (OSError, RuntimeError):
        _write_state_file(app_directory, {
            "state": "unknown",
            "pid": pid,
            "detail": "The tunnel-client executable path could not be verified.",
        })
        return
    _write_state_file(app_directory, {
        "state": "running",
        "pid": pid,
        "creation_time": identity["creation_time"],
        "executable": resolved_executable,
    })

def _mark_process_stopped(app_directory: Path, pid: int | None) -> None:
    if not isinstance(pid, int):
        return
    state_path = _process_state_path(app_directory)
    try:
        current = json.loads(state_path.read_text(encoding="utf-8"))
        current_pid = current.get("pid")
        if current_pid is not None and int(current_pid) != pid:
            return
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    _write_state_file(app_directory, {
        "state": "stopped",
        "pid": pid,
        "detail": "The manager stopped the tunnel-client process.",
    })


def inspect_external_process(app_directory: Path) -> dict[str, Any]:
    """Return running/stopped/unknown without trusting a PID alone."""
    state_path = _process_state_path(app_directory)
    if not state_path.is_file():
        return {
            "state": "unknown", "pid": None,
            "detail": "No process state has been registered by the desktop manager yet.",
        }
    try:
        payload = json.loads(state_path.read_text(encoding="utf-8"))
        recorded_state = payload.get("state")
        if recorded_state == "unknown":
            return {
                "state": "unknown", "pid": payload.get("pid"),
                "detail": payload.get("detail", "The process identity could not be verified."),
            }
        if recorded_state == "stopped":
            return {
                "state": "stopped", "pid": payload.get("pid"),
                "detail": payload.get("detail", "The desktop manager stopped the process."),
            }
        if recorded_state != "running":
            raise ValueError("Unexpected process state.")
        pid = int(payload["pid"])
        expected_creation = int(payload["creation_time"])
        expected_executable = str(Path(payload["executable"]).resolve())
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, json.JSONDecodeError):
        return {"state": "unknown", "pid": None, "detail": "The process identity record is invalid."}

    if os.name != "nt":
        return {
            "state": "unknown", "pid": pid,
            "detail": "External process identity checks require Windows.",
        }

    try:
        actual = _windows_process_identity(pid)
    except (OSError, AttributeError, ctypes.ArgumentError):
        return {
            "state": "unknown", "pid": pid,
            "detail": "Windows could not query the registered process.",
        }
    if actual is None:
        return {"state": "stopped", "pid": pid, "detail": "The registered process is no longer running."}
    if "unavailable_error" in actual:
        error = actual["unavailable_error"]
        if error == 5:
            return {
                "state": "unknown", "pid": pid,
                "detail": "Windows denied access to verify the registered process.",
            }
        return {"state": "stopped", "pid": pid, "detail": "The registered process is no longer accessible."}

    try:
        actual_executable = str(Path(actual["executable"]).resolve())
    except (OSError, RuntimeError):
        actual_executable = actual["executable"]
    if actual["creation_time"] != expected_creation or actual_executable.casefold() != expected_executable.casefold():
        return {"state": "stopped", "pid": pid, "detail": "The registered PID has been reused by another process."}
    return {"state": "running", "pid": pid, "detail": "The registered tunnel-client process is running."}


class RuntimeManager:
    """Own one tunnel-client process and its log handle.

    tunnel-client supervises the configured stdio MCP command itself, so the
    manager only needs to supervise the tunnel-client process.
    """

    def __init__(self, config: AppConfig, app_directory: Path) -> None:
        self.config = config
        self.app_directory = app_directory
        self.profile_path = app_directory / "profiles" / f"{config.profile_name}.yaml"
        self.log_path = app_directory / "logs" / "tunnel-client.log"
        self._process: subprocess.Popen | None = None
        self._log_handle: IO | None = None
        self._lock = threading.RLock()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    @property
    def exit_code(self) -> int | None:
        with self._lock:
            if self._process is None:
                return None
            return self._process.poll()

    def doctor(self, timeout: int = 45) -> subprocess.CompletedProcess:
        self.config.validate()
        key = read_runtime_key()
        if not key:
            raise RuntimeError("No runtime API key is stored in Windows Credential Manager.")

        write_profile(self.config, self.profile_path)
        environment = sanitized_environment()
        environment["CONTROL_PLANE_API_KEY"] = key
        environment["MCP_WORKSPACE_ROOT"] = self.config.workspace_root

        return subprocess.run(
            [
                self.config.tunnel_client_path,
                "doctor",
                "--config",
                str(self.profile_path),
                "--explain",
            ],
            cwd=str(Path(self.config.server_path).parent),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )

    def start(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return

            self.config.validate()
            key = read_runtime_key()
            if not key:
                raise RuntimeError("No runtime API key is stored in Windows Credential Manager.")

            write_profile(self.config, self.profile_path)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_handle = self.log_path.open("w", encoding="utf-8")
            environment = sanitized_environment()
            environment["CONTROL_PLANE_API_KEY"] = key
            environment["MCP_WORKSPACE_ROOT"] = self.config.workspace_root
            environment["MCP_ACTIVITY_LOG"] = str(self.app_directory / "logs" / "agent-activity.jsonl")

            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                self._process = subprocess.Popen(
                    [
                        self.config.tunnel_client_path,
                        "run",
                        "--profile-file",
                        str(self.profile_path),
                    ],
                    cwd=str(Path(self.config.server_path).parent),
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=self._log_handle,
                    stderr=subprocess.STDOUT,
                    shell=False,
                    creationflags=creation_flags,
                )
                _write_process_state(self.app_directory, self._process, self.config.tunnel_client_path)
            except OSError:
                self._log_handle.close()
                self._log_handle = None
                self._process = None
                raise

    def stop(self, timeout: int = 10) -> None:
        with self._lock:
            process = self._process
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

            self._process = None
            _mark_process_stopped(self.app_directory, process.pid if process is not None else None)
            if self._log_handle is not None:
                self._log_handle.close()
                self._log_handle = None
