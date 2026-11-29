"""Generate an isolated tunnel-client profile without embedding secrets."""

from __future__ import annotations

import json
from pathlib import Path

from bridge_manager.config import AppConfig


def build_profile(config: AppConfig) -> str:
    """Return a tunnel-client YAML profile with Windows-safe command paths.

    The launcher lives beside the packaged server tree. This works for both
    source checkouts and portable distributions without relying on the
    manager's PyInstaller extraction directory.
    """
    config.validate()
    server_directory = Path(config.server_path).resolve().parent
    launcher = server_directory / "bridge_manager" / "mcp_launcher.py"
    if not launcher.is_file():
        # Source-mode compatibility: the launcher is in the repository's
        # bridge_manager package while server.py is at the repository root.
        launcher = Path(__file__).with_name("mcp_launcher.py")

    command_parts = (
        Path(config.python_executable).as_posix(),
        "-s",  # Exclude packages from the Windows user-site directory.
        launcher.resolve().as_posix(),
        Path(config.server_path).as_posix(),
    )
    command = " ".join(f'"{part}"' for part in command_parts)
    return (
        "config_version: 1\n"
        "control_plane:\n"
        f"  tunnel_id: {json.dumps(config.tunnel_id)}\n"
        "  api_key: env:CONTROL_PLANE_API_KEY\n"
        "health:\n"
        "  listen_addr: 127.0.0.1:0\n"
        "mcp:\n"
        "  commands:\n"
        "    - channel: main\n"
        f"      command: {json.dumps(command)}\n"
    )


def write_profile(config: AppConfig, path: Path) -> Path:
    content = build_profile(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path
