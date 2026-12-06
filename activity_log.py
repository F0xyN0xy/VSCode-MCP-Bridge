"""Privacy-conscious JSONL audit trail for MCP tool activity."""

from __future__ import annotations

import inspect
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Callable

_ACTIVITY_ENV = "MCP_ACTIVITY_LOG"
_MAX_LOG_BYTES = 5 * 1024 * 1024
_LOCK = threading.Lock()
_SECRET_PATTERNS = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_ -]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\bsk-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_KEY]"),
)


def _redact(value: str) -> str:
    for pattern, replacement in _SECRET_PATTERNS:
        value = pattern.sub(replacement, value)
    return value[:400]


# Keep the activity trail useful without recording file contents, arbitrary
# payloads, or other potentially sensitive tool arguments.
_SAFE_ARGUMENTS = {
    "project", "path", "subpath", "name", "branch_name", "start_point",
    "severity", "state", "max_count", "max_results", "number", "paths",
    "query",
}
_SAFE_RESULT_FIELDS = {
    "status", "project", "path", "name", "branch", "result_count",
    "changed_files", "files_changed", "verified", "truncated", "commit",
}


def activity_log_path() -> Path | None:
    raw = os.environ.get(_ACTIVITY_ENV, "").strip()
    return Path(raw).expanduser() if raw else None


def _safe_value(value: Any, *, limit: int = 240) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = str(value) if isinstance(value, str) else value
        if isinstance(text, str):
            return _redact(text)[:limit]
        return text
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value[:50]]
    return f"<{type(value).__name__}>"


def _safe_arguments(args: tuple[Any, ...], kwargs: dict[str, Any], function) -> dict[str, Any]:
    try:
        bound = inspect.signature(function).bind_partial(*args, **kwargs)
        bound.apply_defaults()
        values = bound.arguments
    except (TypeError, ValueError):
        values = kwargs
    return {
        key: _safe_value(value, limit=160 if key == "query" else 240)
        for key, value in values.items()
        if key in _SAFE_ARGUMENTS
    }


def _safe_result(result: Any) -> dict[str, Any]:
    if not isinstance(result, dict):
        return {}
    return {
        key: _safe_value(value)
        for key, value in result.items()
        if key in _SAFE_RESULT_FIELDS and isinstance(value, (str, int, float, bool))
    }


def _append_event(event: dict[str, Any]) -> None:
    path = activity_log_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
        with _LOCK:
            if path.exists() and path.stat().st_size >= _MAX_LOG_BYTES:
                rotated = path.with_suffix(path.suffix + ".1")
                try:
                    rotated.unlink(missing_ok=True)
                except OSError:
                    pass
                path.replace(rotated)
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(encoded)
    except (OSError, TypeError, ValueError) as exc:
        try:
            print(f"[activity-log] Could not write activity history ({type(exc).__name__}).", file=sys.stderr)
        except Exception:
            pass


def record_manager_event(action: str, *, outcome: str = "info", detail: str = "") -> None:
    """Record a short manager lifecycle event without secrets or exception tracebacks."""
    _append_event({
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "kind": "manager",
        "action": str(action)[:100],
        "outcome": outcome if outcome in {"info", "success", "warning", "error"} else "info",
        "detail": _redact(str(detail)),
    })


def activity_logged(function: Callable):
    """Record MCP tool outcomes and allow the original exception to propagate."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        started = time.perf_counter()
        try:
            result = function(*args, **kwargs)
        except Exception as exc:
            _append_event({
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "kind": "tool",
                "tool": function.__name__,
                "arguments": _safe_arguments(args, kwargs, function),
                "outcome": "error",
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "error_type": type(exc).__name__,
                "error": _redact(str(exc)),
            })
            raise
        _append_event({
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "kind": "tool",
            "tool": function.__name__,
            "arguments": _safe_arguments(args, kwargs, function),
            "outcome": "success",
            "duration_ms": round((time.perf_counter() - started) * 1000),
            "result": _safe_result(result),
        })
        return result

    return wrapped
