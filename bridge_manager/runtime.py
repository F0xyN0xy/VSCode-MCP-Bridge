"""Foreground-process lifecycle primitives for the desktop manager."""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import IO

from bridge_manager.config import AppConfig
from bridge_manager.credentials import read_runtime_key
from bridge_manager.profile import write_profile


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
        environment = os.environ.copy()
        environment["CONTROL_PLANE_API_KEY"] = key
        environment["MCP_WORKSPACE_ROOT"] = self.config.workspace_root
        environment.pop("OPENAI_ADMIN_KEY", None)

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
            environment = os.environ.copy()
            environment["CONTROL_PLANE_API_KEY"] = key
            environment["MCP_WORKSPACE_ROOT"] = self.config.workspace_root
            environment.pop("OPENAI_ADMIN_KEY", None)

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
            except OSError:
                self._log_handle.close()
                self._log_handle = None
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
            if self._log_handle is not None:
                self._log_handle.close()
                self._log_handle = None
