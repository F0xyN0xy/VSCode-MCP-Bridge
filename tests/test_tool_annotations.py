"""Verify that every MCP tool publishes complete, explicit behavior annotations."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVER_FILE = PROJECT_ROOT / "server.py"
EXPECTED_HINTS = {
    "readOnlyHint",
    "destructiveHint",
    "idempotentHint",
    "openWorldHint",
}
EXPECTED_TOOLS = {
    "create_project": (False, False, False, False),
    "list_projects": (True, False, True, False),
    "list_files": (True, False, True, False),
    "read_file": (True, False, True, False),
    "create_directory": (False, False, False, False),
    "write_file": (False, True, True, False),
    "search_files": (True, False, True, False),
    "search_text": (True, False, True, False),
    "get_project_tree": (True, False, True, False),
    "get_file_info": (True, False, True, False),
    "git_status": (True, False, True, False),
    "git_diff": (True, False, True, False),
    "git_log": (True, False, True, False),
    "git_branch": (True, False, True, False),
    "git_show": (True, False, True, False),
    "git_add": (False, False, True, False),
    "git_commit": (False, False, False, False),
    "git_push": (False, False, True, True),
    "vscode_diagnostics": (True, False, True, False),
    "vscode_diagnostic_summary": (True, False, True, False),
}
HINT_FIELDS = (
    "readOnlyHint",
    "destructiveHint",
    "idempotentHint",
    "openWorldHint",
)


class MCPToolAnnotationTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_tool_has_four_explicit_boolean_hints(self):
        with tempfile.TemporaryDirectory(prefix="mcp-bridge-annotations-") as workspace:
            environment = os.environ.copy()
            environment["MCP_WORKSPACE_ROOT"] = workspace
            environment.pop("CONTROL_PLANE_API_KEY", None)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=[str(SERVER_FILE)],
                cwd=str(PROJECT_ROOT),
                env=environment,
            )

            async with Client(server=parameters) as client:
                response = await client.list_tools()

            discovered = {tool.name: tool for tool in response.tools}
            self.assertEqual(set(discovered), set(EXPECTED_TOOLS))

            for name, expected_values in EXPECTED_TOOLS.items():
                with self.subTest(tool=name):
                    tool_payload = discovered[name].model_dump(by_alias=True)
                    self.assertTrue(tool_payload.get("title"), "Missing display title")
                    annotations = tool_payload.get("annotations")
                    self.assertIsInstance(annotations, dict)
                    self.assertTrue(EXPECTED_HINTS.issubset(annotations))
                    for field in HINT_FIELDS:
                        self.assertIs(type(annotations[field]), bool)
                    actual_values = tuple(annotations[field] for field in HINT_FIELDS)
                    self.assertEqual(actual_values, expected_values)


if __name__ == "__main__":
    unittest.main()
