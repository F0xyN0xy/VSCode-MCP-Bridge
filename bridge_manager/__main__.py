"""Module entry point: launch the manager or run a CLI subcommand."""

from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) > 1:
        from bridge_manager.cli import main as cli_main
        return cli_main(sys.argv[1:])

    from bridge_manager.desktop import main as manager_main
    manager_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
