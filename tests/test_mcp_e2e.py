"""End-to-end tests for the real MCP stdio server process."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVER_FILE = PROJECT_ROOT / "server.py"


class MCPStdioEndToEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_project_lifecycle_and_workspace_boundaries(self):
        with tempfile.TemporaryDirectory(prefix="mcp-bridge-e2e-") as workspace:
            environment = os.environ.copy()
            environment["MCP_WORKSPACE_ROOT"] = workspace
            # This test launches the local server directly, not the tunnel.
            environment.pop("CONTROL_PLANE_API_KEY", None)

            parameters = StdioServerParameters(
                command=sys.executable,
                args=[str(SERVER_FILE)],
                cwd=str(PROJECT_ROOT),
                env=environment,
            )

            async with Client(server=parameters) as client:
                listed_tools = await client.list_tools()
                tool_names = {tool.name for tool in listed_tools.tools}
                self.assertIn("create_project", tool_names)

                project_name = "E2E Project"
                created = await client.call_tool(
                    "create_project", {"name": project_name}
                )
                self.assertFalse(created.is_error, created.content)
                project_path = Path(workspace) / project_name
                self.assertTrue(project_path.is_dir())

                projects = await client.call_tool("list_projects", {})
                self.assertFalse(projects.is_error, projects.content)
                project_listing = str(
                    projects.structured_content or projects.content
                )
                self.assertIn(project_name, project_listing)

                directory = await client.call_tool(
                    "create_directory",
                    {"project": project_name, "path": "src"},
                )
                self.assertFalse(directory.is_error, directory.content)

                written = await client.call_tool(
                    "write_file",
                    {
                        "project": project_name,
                        "path": "src/main.py",
                        "content": 'print("MCP E2E passed")\n',
                    },
                )
                self.assertFalse(written.is_error, written.content)

                read_back = await client.call_tool(
                    "read_file",
                    {"project": project_name, "path": "src/main.py"},
                )
                self.assertFalse(read_back.is_error, read_back.content)
                read_payload = read_back.structured_content or read_back.content
                self.assertIn("MCP E2E passed", str(read_payload))

                # Issue #28: get_project_tree must return a concise tool error
                # when the selected subpath exists but is a file, not a folder.
                file_as_tree = await client.call_tool(
                    "get_project_tree",
                    {"project": project_name, "subpath": "src/main.py"},
                )
                self.assertTrue(file_as_tree.is_error)
                file_as_tree_message = str(file_as_tree.content)
                self.assertIn("not a directory", file_as_tree_message.lower())
                self.assertNotIn("Traceback", file_as_tree_message)
                self.assertNotIn("UnexpectedToolError", file_as_tree_message)

                duplicate = await client.call_tool(
                    "create_project", {"name": project_name}
                )
                self.assertTrue(duplicate.is_error)

                invalid_names = (
                    "..",
                    "../escape",
                    ".hidden",
                    "CON",
                    "name.",
                    "bad/name",
                    "bad\\\\name",
                )
                for invalid_name in invalid_names:
                    with self.subTest(name=invalid_name):
                        rejected = await client.call_tool(
                            "create_project", {"name": invalid_name}
                        )
                        self.assertTrue(
                            rejected.is_error,
                            f"Unsafe project name was accepted: {invalid_name!r}",
                        )

                # A project may disappear after it was selected from a previous
                # list_projects response. The server must return a concise MCP
                # error instead of leaking pathlib's FileNotFoundError traceback.
                stale_name = "StaleProject"
                stale_created = await client.call_tool(
                    "create_project", {"name": stale_name}
                )
                self.assertFalse(stale_created.is_error, stale_created.content)
                (Path(workspace) / stale_name).rmdir()
                stale_selection = await client.call_tool(
                    "create_directory",
                    {"project": stale_name, "path": "src"},
                )
                self.assertTrue(stale_selection.is_error)
                stale_message = str(stale_selection.content)
                self.assertIn("no longer available", stale_message)
                self.assertNotIn("Traceback", stale_message)

                empty_project = await client.call_tool(
                    "create_directory",
                    {"project": "", "path": "src"},
                )
                self.assertTrue(empty_project.is_error)
                self.assertIn("Invalid project name", str(empty_project.content))
                self.assertNotIn("Traceback", str(empty_project.content))

                escaped_write = await client.call_tool(
                    "write_file",
                    {
                        "project": project_name,
                        "path": "../outside.txt",
                        "content": "must not escape",
                    },
                )
                self.assertTrue(escaped_write.is_error)
                self.assertFalse((Path(workspace) / "outside.txt").exists())

                # Expected filesystem validation failures must be ordinary MCP
                # tool errors, never UnexpectedToolError tracebacks.
                traversal_directory = await client.call_tool(
                    "create_directory",
                    {"project": project_name, "path": "../outside"},
                )
                self.assertTrue(traversal_directory.is_error)
                self.assertIn(
                    "Parent-directory traversal",
                    str(traversal_directory.content),
                )
                self.assertNotIn("Traceback", str(traversal_directory.content))

                blocked_secret = Path(workspace) / project_name / ".env"
                blocked_secret.write_text("TOKEN=do-not-read", encoding="utf-8")
                secret_read = await client.call_tool(
                    "read_file",
                    {"project": project_name, "path": ".env"},
                )
                self.assertTrue(secret_read.is_error)
                self.assertIn(
                    "credential-sensitive",
                    str(secret_read.content),
                )
                self.assertNotIn("Traceback", str(secret_read.content))

                oversized = Path(workspace) / project_name / "oversized.txt"
                oversized.write_bytes(b"x" * (1024 * 1024 + 1))
                oversized_read = await client.call_tool(
                    "read_file",
                    {"project": project_name, "path": "oversized.txt"},
                )
                self.assertTrue(oversized_read.is_error)
                self.assertIn("1 MB read limit", str(oversized_read.content))
                self.assertNotIn("Traceback", str(oversized_read.content))

            # Exiting the Client context must stop the child MCP server.
            self.assertTrue(project_path.is_dir())


if __name__ == "__main__":
    unittest.main()
