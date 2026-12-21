"""Check the exact MCP server selected by the Bridge Manager configuration."""

from __future__ import annotations

import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters

from bridge_manager.config import load_config
from bridge_manager.environment import sanitized_environment


REQUIRED_EDITOR_TOOLS = {
    "vscode_editor_status",
    "vscode_open_file",
    "vscode_close_file",
    "vscode_type_text",
}


class ConfiguredServerToolDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_manager_configured_server_exposes_editor_tools(self):
        config = load_config(require_files=True)
        self.assertIsNotNone(
            config,
            "No Bridge Manager configuration was found. Run this test on the "
            "machine where the tunnel is configured.",
        )

        server_path = Path(config.server_path).resolve(strict=True)
        python_path = Path(config.python_executable).resolve(strict=True)
        launcher_path = (
            server_path.parent / "bridge_manager" / "mcp_launcher.py"
        ).resolve(strict=True)

        environment = sanitized_environment()
        environment["MCP_WORKSPACE_ROOT"] = config.workspace_root

        parameters = StdioServerParameters(
            command=str(python_path),
            args=["-s", str(launcher_path), str(server_path)],
            cwd=str(server_path.parent),
            env=environment,
        )

        print(f"Configured MCP server: {server_path}")
        print(f"Configured Python: {python_path}")
        print(f"Configured launcher: {launcher_path}")

        async with Client(server=parameters) as client:
            response = await client.list_tools()

        discovered = {tool.name for tool in response.tools}
        missing = sorted(REQUIRED_EDITOR_TOOLS - discovered)

        print(f"Advertised tool count: {len(discovered)}")
        print(f"Missing editor tools: {missing or 'none'}")
        print(f"Advertised tools: {', '.join(sorted(discovered))}")

        self.assertFalse(
            missing,
            "The server selected in Bridge Manager does not expose all editor "
            f"tools. Missing: {missing}. Server: {server_path}. "
            f"Python: {python_path}. Advertised count: {len(discovered)}.",
        )


if __name__ == "__main__":
    unittest.main()
