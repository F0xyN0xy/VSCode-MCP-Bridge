"""PyInstaller entry point for the console command-line client."""

from bridge_manager.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
