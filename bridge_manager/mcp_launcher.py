"""Launch server.py without forwarding tunnel credentials into the MCP process."""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Expected the absolute path to server.py.")

    server_path = Path(sys.argv[1]).resolve(strict=True)
    if not server_path.is_file() or server_path.name.lower() != "server.py":
        raise SystemExit("The configured MCP server path is invalid.")

    # runpy.run_path() does not guarantee that the script's containing
    # directory is importable. Add it explicitly so sibling modules such as
    # git_tools.py resolve regardless of the tunnel-client working directory.
    server_directory = str(server_path.parent)
    if server_directory in sys.path:
        sys.path.remove(server_directory)
    sys.path.insert(0, server_directory)

    # The tunnel client needs this key, but the MCP server does not.
    os.environ.pop("CONTROL_PLANE_API_KEY", None)
    os.environ.pop("OPENAI_API_KEY", None)
    sys.argv = [str(server_path)]
    runpy.run_path(str(server_path), run_name="__main__")


if __name__ == "__main__":
    main()
