"""Generate client-neutral stdio MCP configuration for local clients."""

from __future__ import annotations

import json
from pathlib import Path


def build_stdio_server_config(
    *,
    python_executable: str | Path,
    server_path: str | Path,
    workspace_root: str | Path,
) -> dict[str, object]:
    """Build the standard command/args/env server entry used by stdio MCP clients.

    This returns only the server entry, not a client-specific outer config file.
    Clients differ in where and how they store their MCP server definitions.
    """
    python = Path(python_executable).expanduser()
    server = Path(server_path).expanduser()
    workspace = Path(workspace_root).expanduser()

    for label, path in (
        ("Python executable", python),
        ("MCP server", server),
        ("Workspace folder", workspace),
    ):
        if not path.is_absolute():
            raise ValueError(f"{label} path must be absolute.")

    if not python.is_file():
        raise ValueError("Python executable does not exist or is not a file.")
    if not server.is_file() or server.name.lower() != "server.py":
        raise ValueError("MCP server path must point to an existing server.py file.")
    if not workspace.is_dir():
        raise ValueError("Workspace folder does not exist or is not a directory.")

    return {
        "command": str(python.resolve()),
        "args": [str(server.resolve())],
        "env": {"MCP_WORKSPACE_ROOT": str(workspace.resolve())},
    }


def format_stdio_server_config(**kwargs: str | Path) -> str:
    """Return a copyable, formatted JSON server entry."""
    return json.dumps(build_stdio_server_config(**kwargs), indent=2)
