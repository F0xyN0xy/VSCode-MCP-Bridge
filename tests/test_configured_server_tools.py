"""Verify that the configured or repository MCP server exposes editor tools."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters

from bridge_manager.config import load_config
from bridge_manager.environment import sanitized_environment


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_EDITOR_TOOLS = {
    "vscode_editor_status",
    "vscode_open_file",
    "vscode_close_file",
    "vscode_type_text",
}


class ConfiguredServerToolDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_server_exposes_editor_tools(self):
        config = load_config(require_files=True)

        # Developer machines should exercise the exact server selected by
        # Bridge Manager. CI runners do not have a personal Bridge Manager
        # configuration, so verify the server from this checkout instead.
        with tempfile.TemporaryDirectory(prefix="mcp-editor-tools-") as fallback_workspace:
            if config is not None:
                server_path = Path(config.server_path).resolve(strict=True)
                python_path = Path(config.python_executable).resolve(strict=True)
                workspace_root = config.workspace_root
                source = "Bridge Manager configuration"
            else:
                server_path = (PROJECT_ROOT / "server.py").resolve(strict=True)
                python_path = Path(sys.executable).resolve(strict=True)
                workspace_root = fallback_workspace
                source = "repository checkout (no Bridge Manager configuration)"

            launcher_path = (
                server_path.parent / "bridge_manager" / "mcp_launcher.py"
            ).resolve(strict=True)

            environment = sanitized_environment()
            environment["MCP_WORKSPACE_ROOT"] = workspace_root

            parameters = StdioServerParameters(
                command=str(python_path),
                args=["-s", str(launcher_path), str(server_path)],
                cwd=str(server_path.parent),
                env=environment,
            )

            print(f"Server discovery source: {source}")
            print(f"MCP server: {server_path}")
            print(f"Python: {python_path}")
            print(f"Launcher: {launcher_path}")

            async with Client(server=parameters) as client:
                response = await client.list_tools()

            discovered = {tool.name for tool in response.tools}
            missing = sorted(REQUIRED_EDITOR_TOOLS - discovered)

            print(f"Advertised tool count: {len(discovered)}")
            print(f"Missing editor tools: {missing or 'none'}")
            print(f"Advertised tools: {', '.join(sorted(discovered))}")

            self.assertFalse(
                missing,
                "The selected MCP server does not expose all editor tools. "
                f"Missing: {missing}. Server: {server_path}. "
                f"Python: {python_path}. Advertised count: {len(discovered)}.",
            )


if __name__ == "__main__":
    unittest.main()
