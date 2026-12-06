"""Command-line diagnostics and configuration interface for VS Code MCP Bridge."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from bridge_manager import __version__
from bridge_manager.config import get_config_directory, load_config
from bridge_manager.credentials import has_runtime_key
from bridge_manager.runtime import RuntimeManager, inspect_external_process

_LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
_LEVEL_PATTERN = re.compile(r"\b(DEBUG|INFO|WARN(?:ING)?|ERROR|CRITICAL)\b", re.I)


def _emit(payload: dict[str, Any], *, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    for key, value in payload.items():
        if isinstance(value, dict):
            print(f"{key}:")
            for child_key, child_value in value.items():
                print(f"  {child_key}: {child_value}")
        else:
            print(f"{key}: {value}")


def _load_configuration():
    try:
        config = load_config(require_files=True)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    if config is None:
        raise RuntimeError(
            "No configuration found. Run 'python -m bridge_manager' to open the setup manager."
        )
    return config


def _config_payload(config) -> dict[str, Any]:
    # AppConfig deliberately contains no credentials; the Runtime API key is
    # stored separately in Windows Credential Manager.
    return asdict(config)


def command_version(args: argparse.Namespace) -> int:
    _emit(
        {
            "application": "VS Code MCP Bridge",
            "version": __version__,
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        as_json=args.json,
    )
    return 0


def command_config(args: argparse.Namespace) -> int:
    config = _load_configuration()
    if args.config_action == "validate":
        config.validate(require_files=True)
        payload = {"valid": True, "message": "Configuration and configured files are valid."}
    else:
        payload = {"configuration": _config_payload(config)}
    _emit(payload, as_json=args.json)
    return 0


def command_status(args: argparse.Namespace) -> int:
    config = _load_configuration()
    app_directory = get_config_directory()
    log_path = app_directory / "logs" / "tunnel-client.log"
    payload = {
        "configuration": "valid",
        "runtime_api_key": "available" if has_runtime_key() else "missing",
        "tunnel_process": inspect_external_process(app_directory),
        "workspace": config.workspace_root,
        "log_file": str(log_path),
        "log_file_exists": log_path.is_file(),
    }
    _emit(payload, as_json=args.json)
    return 0 if payload["runtime_api_key"] == "available" else 2


def command_doctor(args: argparse.Namespace) -> int:
    config = _load_configuration()
    manager = RuntimeManager(config, get_config_directory())
    result = manager.doctor(timeout=args.timeout)
    payload = {
        "passed": result.returncode == 0,
        "exit_code": result.returncode,
        "output": (result.stdout or "")[-12000:],
    }
    _emit(payload, as_json=args.json)
    return 0 if result.returncode == 0 else 1


def _parse_since(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError(
            "--since must be an ISO-8601 timestamp, for example 2026-12-06T16:00:00"
        ) from exc
    return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo else parsed


def _line_datetime(line: str) -> datetime | None:
    stamp = line[:19]
    try:
        return datetime.strptime(stamp, "%Y/%m/%d %H:%M:%S")
    except ValueError:
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo else parsed
        except ValueError:
            return None


def _matches_log_filters(line: str, minimum_level: str | None, since: datetime | None) -> bool:
    if minimum_level:
        match = _LEVEL_PATTERN.search(line)
        if match:
            raw = match.group(1).upper()
            actual = "WARNING" if raw.startswith("WARN") else raw
            if _LEVELS.get(actual, 0) < _LEVELS[minimum_level]:
                return False
    if since:
        timestamp = _line_datetime(line)
        if timestamp is not None and timestamp < since:
            return False
    return True


def _write_log_lines(lines: list[str], args: argparse.Namespace, since: datetime | None) -> None:
    selected = [line for line in lines if _matches_log_filters(line, args.level, since)]
    selected = selected[-args.lines:]
    if args.json:
        _emit({"path": str(args.log_path), "lines": [line.rstrip("\r\n") for line in selected]}, as_json=True)
    else:
        for line in selected:
            sys.stdout.write(line)
        sys.stdout.flush()


def command_logs(args: argparse.Namespace) -> int:
    log_path = Path(args.path).expanduser() if args.path else (
        get_config_directory() / "logs" / "tunnel-client.log"
    )
    if not log_path.is_file():
        raise RuntimeError(f"Log file does not exist: {log_path}")
    if args.follow and args.json:
        raise RuntimeError("--follow cannot be combined with --json.")
    since = _parse_since(args.since)
    args.log_path = log_path

    try:
        with log_path.open("r", encoding="utf-8", errors="replace") as handle:
            lines = handle.readlines()
            _write_log_lines(lines, args, since)
            if not args.follow:
                return 0
            handle.seek(0, 2)
            while True:
                line = handle.readline()
                if not line:
                    time.sleep(0.25)
                    continue
                if _matches_log_filters(line, args.level, since):
                    sys.stdout.write(line)
                    sys.stdout.flush()
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        raise RuntimeError(f"Could not read log file: {exc}") from exc


def command_manager(_args: argparse.Namespace) -> int:
    from bridge_manager.desktop import main

    main()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vscodemcp",
        description="Inspect and diagnose the local VS Code MCP Bridge installation.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    version_parser = subparsers.add_parser("version", help="Show application and Python versions.")
    version_parser.add_argument("--json", action="store_true", help="Print JSON.")
    version_parser.set_defaults(handler=command_version)

    status_parser = subparsers.add_parser("status", help="Inspect configuration, process and local readiness.")
    status_parser.add_argument("--json", action="store_true", help="Print JSON.")
    status_parser.set_defaults(handler=command_status)

    config_parser = subparsers.add_parser("config", help="Inspect or validate saved configuration.")
    config_subparsers = config_parser.add_subparsers(dest="config_action", required=True)
    for action, help_text in (
        ("show", "Show saved non-secret configuration."),
        ("validate", "Validate configuration and referenced files."),
    ):
        child = config_subparsers.add_parser(action, help=help_text)
        child.add_argument("--json", action="store_true", help="Print JSON.")
        child.set_defaults(handler=command_config)

    doctor_parser = subparsers.add_parser("doctor", help="Run the tunnel-client configuration diagnostic.")
    doctor_parser.add_argument("--timeout", type=int, default=45, help="Diagnostic timeout in seconds (default: 45).")
    doctor_parser.add_argument("--json", action="store_true", help="Print JSON.")
    doctor_parser.set_defaults(handler=command_doctor)

    logs_parser = subparsers.add_parser("logs", help="Read or follow tunnel-client log output.")
    logs_parser.add_argument("-n", "--lines", type=int, default=100, help="Number of trailing matching lines (default: 100).")
    logs_parser.add_argument("--path", help="Read a specific log file.")
    logs_parser.add_argument("--level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), help="Minimum log level.")
    logs_parser.add_argument("--since", help="Only show entries at or after an ISO-8601 timestamp.")
    logs_parser.add_argument("-f", "--follow", action="store_true", help="Continue printing new log entries.")
    logs_parser.add_argument("--json", action="store_true", help="Print JSON (not available with --follow).")
    logs_parser.set_defaults(handler=command_logs)

    manager_parser = subparsers.add_parser("manager", help="Open the desktop manager.")
    manager_parser.set_defaults(handler=command_manager)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "lines", 1) < 1:
        parser.error("--lines must be at least 1")
    if getattr(args, "timeout", 1) < 1:
        parser.error("--timeout must be at least 1 second")
    try:
        return int(args.handler(args))
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
