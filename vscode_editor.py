"""File-based IPC tools for controlling the companion VS Code extension."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import stat
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from mcp.types import ToolAnnotations

from activity_log import activity_logged

MAX_TYPING_TEXT = 20_000
MAX_REQUEST_BYTES = 128 * 1024
REQUEST_TIMEOUT_SECONDS = 3.0
PROJECT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._ -]{1,120}$")
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def editor_directory() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "VSCodeMCPBridge" / "editor"


def workspace_key(project_root: Path) -> str:
    normalized = str(project_root.resolve()).replace("\\", "/").casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _reject_reparse_point(path: Path) -> None:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise ValueError("VS Code editor IPC path could not be inspected.") from exc

    if stat.S_ISLNK(metadata.st_mode):
        raise ValueError("VS Code editor IPC paths cannot be symbolic links.")
    if os.name == "nt" and getattr(metadata, "st_file_attributes", 0) & 0x0400:
        raise ValueError("VS Code editor IPC paths cannot be reparse points.")


def _prepare_directory(path: Path) -> None:
    root = editor_directory()
    for item in (root.parent, root, path):
        _reject_reparse_point(item)
    path.mkdir(parents=True, exist_ok=True)
    _reject_reparse_point(path)
    if not path.is_dir():
        raise ValueError("VS Code editor IPC path is not a directory.")


def _workspace_lock(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


def _atomic_json_write(destination: Path, payload: dict[str, Any]) -> None:
    temporary = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_REQUEST_BYTES:
        raise ValueError("VS Code editor request exceeds the size limit.")
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
        os.replace(temporary, destination)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _request_extension(project_root: Path, command: str, arguments: dict[str, Any]) -> dict[str, Any]:
    key = workspace_key(project_root)
    base = editor_directory()
    commands = base / "commands" / key
    responses = base / "responses"
    _prepare_directory(commands)
    _prepare_directory(responses)

    with _workspace_lock(key):
        request_id = uuid.uuid4().hex
        request_path = commands / f"{request_id}.json"
        response_path = responses / f"{request_id}.json"
        payload = {
            "schema_version": 1,
            "request_id": request_id,
            "workspace": str(project_root.resolve()),
            "command": command,
            "arguments": arguments,
        }
        _atomic_json_write(request_path, payload)

        timeout = REQUEST_TIMEOUT_SECONDS
        if command == "type_file":
            timeout = min(600.0, max(REQUEST_TIMEOUT_SECONDS, len(arguments.get("content", "")) / arguments.get("typing_speed", 45) + 10.0))
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                if response_path.exists():
                    _reject_reparse_point(response_path)
                    response = json.loads(response_path.read_text(encoding="utf-8"))
                    if not isinstance(response, dict) or response.get("request_id") != request_id:
                        raise ValueError("VS Code extension returned an invalid response.")
                    return response
                time.sleep(0.05)
        finally:
            request_path.unlink(missing_ok=True)
            response_path.unlink(missing_ok=True)

    return {
        "status": "extension_unavailable",
        "message": (
            "The VS Code companion extension did not respond. Use the existing "
            "workspace file tools for background/API edits."
        ),
    }


def _read_editor_status(project_root: Path) -> dict[str, Any]:
    key = workspace_key(project_root)
    status_path = editor_directory() / "status" / f"{key}.json"
    _reject_reparse_point(status_path.parent.parent)
    _reject_reparse_point(status_path.parent)
    _reject_reparse_point(status_path)
    if not status_path.is_file():
        return {"available": False, "focused": False, "status": "not_connected"}

    try:
        payload = json.loads(status_path.read_text(encoding="utf-8"))
        age = max(0.0, time.time() - float(payload["updated_at"]))
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return {"available": False, "focused": False, "status": "invalid_status"}

    available = age <= 10 and os.path.normcase(str(payload.get("workspace", ""))) == os.path.normcase(str(project_root.resolve()))
    return {
        "available": available,
        "focused": bool(payload.get("focused")) if available else False,
        "status": "connected" if available else "stale",
        "age_seconds": round(age, 2),
    }


def _write_background(target: Path, content: str, overwrite: bool, is_sensitive_file) -> dict[str, Any]:
    """Atomically write content when visible VS Code typing is not appropriate."""
    if target.exists() and not overwrite:
        raise ValueError("The file already exists. Set overwrite=true to replace it.")
    if target.exists() and (not target.is_file() or is_sensitive_file(target)):
        raise ValueError("The requested path is not an editable project file.")
    temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return {
        "status": "written",
        "mode": "api",
        "message": "File was written immediately because VS Code was not actively focused.",
        "characters_written": len(content),
    }

def register_vscode_editor_tools(server, get_project, resolve_inside, resolve_write_target, is_sensitive_file) -> None:
    """Register tools that communicate with the VS Code companion extension."""

    @server.tool(
        title="Get VS Code editor status",
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )
    @activity_logged
    def vscode_editor_status(project: str) -> dict[str, Any]:
        """Check whether the companion extension is connected and VS Code is focused."""
        project_root = get_project(project)
        return {"project": project, **_read_editor_status(project_root)}

    @server.tool(
        title="Open file in VS Code",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )
    @activity_logged
    async def vscode_open_file(project: str, path: str) -> dict[str, Any]:
        """Open a permitted project file in a VS Code editor tab."""
        project_root = get_project(project)
        target = resolve_inside(project_root, path)
        if not target.is_file() or is_sensitive_file(target):
            raise ValueError("The requested path is not an accessible project file.")
        result = await asyncio.to_thread(
            _request_extension, project_root, "open_file",
            {"path": target.relative_to(project_root).as_posix()},
        )
        return {"project": project, "path": target.relative_to(project_root).as_posix(), **result}

    @server.tool(
        title="Close file in VS Code",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )
    @activity_logged
    async def vscode_close_file(project: str, path: str) -> dict[str, Any]:
        """Close a permitted project file's editor tab without changing its contents."""
        project_root = get_project(project)
        target = resolve_inside(project_root, path)
        if not target.is_file() or is_sensitive_file(target):
            raise ValueError("The requested path is not an accessible project file.")
        result = await asyncio.to_thread(
            _request_extension, project_root, "close_file",
            {"path": target.relative_to(project_root).as_posix()},
        )
        return {"project": project, "path": target.relative_to(project_root).as_posix(), **result}

    @server.tool(
        title="Type text visibly in VS Code",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False
        ),
    )
    @activity_logged
    async def vscode_type_text(
        project: str,
        path: str,
        content: str,
        overwrite: bool = False,
        typing_speed: int = 45,
    ) -> dict[str, Any]:
        """Replace a project file by visibly typing into VS Code; use write_file for fast background edits."""
        if not isinstance(content, str):
            raise ValueError("content must be a string.")
        if len(content) > MAX_TYPING_TEXT:
            return {
                "status": "use_api",
                "reason": f"Visible typing is limited to {MAX_TYPING_TEXT} characters; use write_file for larger edits.",
            }
        if not 40 <= typing_speed <= 100:
            raise ValueError("typing_speed must be between 40 and 100 characters per second.")

        project_root = get_project(project)
        target = resolve_write_target(project_root, path)
        if target.exists():
            if not target.is_file() or is_sensitive_file(target):
                raise ValueError("The requested path is not an editable project file.")
            if not overwrite:
                raise ValueError("The file already exists. Set overwrite=true to replace it visibly.")
        elif not target.parent.is_dir():
            raise ValueError("The parent directory must exist before visible typing can create a file.")

        relative = target.relative_to(project_root).as_posix()
        editor_status = _read_editor_status(project_root)
        if not editor_status.get("available") or not editor_status.get("focused"):
            result = await asyncio.to_thread(_write_background, target, content, overwrite, is_sensitive_file)
            return {"project": project, "path": relative, **result}

        result = await asyncio.to_thread(
            _request_extension, project_root, "type_file",
            {"path": relative, "content": content, "typing_speed": typing_speed, "create_if_missing": True},
        )
        if result.get("status") in {"not_focused", "extension_unavailable"}:
            result = await asyncio.to_thread(_write_background, target, content, overwrite, is_sensitive_file)
        return {"project": project, "path": relative, **result}
