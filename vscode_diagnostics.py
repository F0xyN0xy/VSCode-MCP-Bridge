"""Read-only access to diagnostics exported by the VS Code companion extension."""

import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp.types import ToolAnnotations

from activity_log import activity_logged

MAX_DIAGNOSTICS_FILE_SIZE = 2 * 1024 * 1024
MAX_DIAGNOSTIC_RESULTS = 200
STALE_AFTER_SECONDS = 15 * 60
VALID_SEVERITIES = {"error", "warning", "information", "hint", "all"}
PROJECT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._ -]{1,120}$")


def diagnostics_directory() -> Path:
    """Return the per-user diagnostics directory shared with the VS Code extension."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    else:
        base = Path.home() / "AppData" / "Roaming"
    return base / "VSCodeMCPBridge" / "diagnostics"


def _is_link_or_junction(path: Path) -> bool:
    """Detect symlinks and Windows reparse points without following them."""
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True

    if stat.S_ISLNK(metadata.st_mode):
        return True
    if os.name == "nt" and getattr(metadata, "st_file_attributes", 0) & 0x0400:
        return True

    is_junction = getattr(path, "is_junction", None)
    if is_junction is not None:
        try:
            return bool(is_junction())
        except OSError:
            return True
    return False


def _diagnostics_path(project: str, project_root: Path) -> Path:
    if not PROJECT_NAME_PATTERN.fullmatch(project) or project in {".", ".."}:
        raise ValueError("Invalid project name for diagnostics lookup.")
    directory = diagnostics_directory()

    # Do not let a redirected app directory or diagnostics folder turn this
    # read-only integration into a path for exposing arbitrary external files.
    for component in (directory.parent, directory):
        if _is_link_or_junction(component):
            raise ValueError(
                "Diagnostics directories cannot be symbolic links or junctions."
            )

    target = directory / f"{project}.json"
    if _is_link_or_junction(target):
        raise ValueError(
            "Diagnostics files cannot be symbolic links or reparse points."
        )
    return target


def _load_snapshot(project: str, project_root: Path) -> dict[str, Any]:
    target = _diagnostics_path(project, project_root)
    if not target.exists():
        return {
            "available": False,
            "status": "not_available",
            "message": (
                "No VS Code diagnostics snapshot exists. Install/enable the "
                "VS Code companion extension and open this project in VS Code."
            ),
            "diagnostics": [],
            "counts": {"error": 0, "warning": 0, "information": 0, "hint": 0},
        }

    try:
        if not target.is_file() or target.stat().st_size > MAX_DIAGNOSTICS_FILE_SIZE:
            raise ValueError("Diagnostics snapshot is not a regular file or exceeds 2 MB.")
        raw = target.read_text(encoding="utf-8")
        snapshot = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("VS Code diagnostics snapshot could not be read.") from exc

    if not isinstance(snapshot, dict):
        raise ValueError("VS Code diagnostics snapshot has an invalid format.")

    recorded_root = snapshot.get("workspace")
    try:
        if not isinstance(recorded_root, str) or Path(recorded_root).resolve() != project_root.resolve():
            return {
                "available": False,
                "status": "workspace_mismatch",
                "message": "The diagnostics snapshot belongs to a different workspace with the same folder name.",
                "diagnostics": [],
                "counts": {"error": 0, "warning": 0, "information": 0, "hint": 0},
            }
    except OSError:
        raise ValueError("Diagnostics snapshot contains an invalid workspace path.")

    generated_at = snapshot.get("generated_at")
    if not isinstance(generated_at, str):
        raise ValueError("Diagnostics snapshot has an invalid timestamp.")
    try:
        timestamp = datetime.fromisoformat(generated_at)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise ValueError("Diagnostics snapshot has an invalid timestamp.")

    age_seconds = max(0, (datetime.now(timezone.utc) - timestamp.astimezone(timezone.utc)).total_seconds())
    diagnostics = snapshot.get("diagnostics")
    if not isinstance(diagnostics, list):
        raise ValueError("Diagnostics snapshot has an invalid diagnostics list.")

    normalized = []
    counts = {"error": 0, "warning": 0, "information": 0, "hint": 0}
    for item in diagnostics[:MAX_DIAGNOSTIC_RESULTS * 10]:
        if not isinstance(item, dict):
            continue
        severity = item.get("severity")
        if severity not in counts:
            continue
        path = item.get("path")
        message = item.get("message")
        if not isinstance(path, str) or not isinstance(message, str):
            continue
        counts[severity] += 1
        normalized.append({
            "severity": severity,
            "path": path[:500],
            "range": item.get("range") if isinstance(item.get("range"), dict) else {},
            "message": message[:2000],
            "source": str(item.get("source") or "")[:120],
            "code": str(item.get("code") or "")[:120],
        })

    stale = age_seconds > STALE_AFTER_SECONDS
    return {
        "available": True,
        "status": "stale" if stale else "current",
        "message": (
            "The latest snapshot is older than 15 minutes; reopen the workspace or wait for VS Code diagnostics to refresh."
            if stale else "Live VS Code diagnostics snapshot."
        ),
        "workspace": str(project_root),
        "generated_at": timestamp.astimezone().isoformat(),
        "age_seconds": round(age_seconds),
        "stale": stale,
        "counts": counts,
        "diagnostics": normalized,
    }


def get_vscode_diagnostics(
    get_project,
    project: str,
    severity: str = "all",
    max_results: int = 100,
) -> dict[str, Any]:
    """Return current VS Code Problems for one project, optionally filtered by severity."""
    if severity not in VALID_SEVERITIES:
        raise ValueError("severity must be error, warning, information, hint, or all.")
    if not 1 <= max_results <= MAX_DIAGNOSTIC_RESULTS:
        raise ValueError(f"max_results must be between 1 and {MAX_DIAGNOSTIC_RESULTS}.")

    project_root = get_project(project)
    snapshot = _load_snapshot(project, project_root)
    diagnostics = snapshot.get("diagnostics", [])
    if severity != "all":
        diagnostics = [item for item in diagnostics if item["severity"] == severity]
    snapshot["diagnostics"] = diagnostics[:max_results]
    snapshot["result_count"] = len(snapshot["diagnostics"])
    snapshot["truncated"] = len(diagnostics) > max_results
    snapshot["filter"] = severity
    return snapshot


def get_vscode_diagnostic_summary(get_project, project: str) -> dict[str, Any]:
    """Return counts and freshness for the VS Code Problems panel without full messages."""
    project_root = get_project(project)
    snapshot = _load_snapshot(project, project_root)
    return {
        key: snapshot[key]
        for key in ("available", "status", "message", "workspace", "generated_at", "age_seconds", "stale", "counts")
        if key in snapshot
    }


def register_vscode_diagnostics_tools(server, get_project) -> None:
    """Register read-only VS Code diagnostics tools on the MCP server."""

    @server.tool(
        title="Read VS Code diagnostics",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def vscode_diagnostics(project: str, severity: str = "all", max_results: int = 100) -> dict[str, Any]:
        """Read VS Code Problems for a project, filtered by error, warning, information, hint, or all."""
        return get_vscode_diagnostics(get_project, project, severity, max_results)

    @server.tool(
        title="Summarize VS Code diagnostics",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def vscode_diagnostic_summary(project: str) -> dict[str, Any]:
        """Summarize VS Code Problems counts and snapshot freshness for a project."""
        return get_vscode_diagnostic_summary(get_project, project)
