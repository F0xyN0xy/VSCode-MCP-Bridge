"""Tests for client-neutral stdio MCP configuration generation."""

import json
import tempfile
import unittest
from pathlib import Path
from typing import cast

from bridge_manager.client_config import build_stdio_server_config, format_stdio_server_config


class ClientConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.python = self.root / "python.exe"
        self.python.write_bytes(b"python")
        self.server = self.root / "server.py"
        self.server.write_text("pass\n", encoding="utf-8")
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def arguments(self):
        return {
            "python_executable": self.python,
            "server_path": self.server,
            "workspace_root": self.workspace,
        }

    def test_builds_stdio_entry_without_tunnel_credentials(self):
        result = build_stdio_server_config(**self.arguments())
        self.assertEqual(result["command"], str(self.python.resolve()))
        self.assertEqual(result["args"], [str(self.server.resolve())])
        self.assertEqual(result["env"], {"MCP_WORKSPACE_ROOT": str(self.workspace.resolve())})
        environment = cast(dict[str, str], result["env"])
        self.assertNotIn("CONTROL_PLANE_API_KEY", environment)
        self.assertNotIn("OPENAI_API_KEY", environment)

    def test_formatted_entry_is_valid_json(self):
        self.assertEqual(json.loads(format_stdio_server_config(**self.arguments())), build_stdio_server_config(**self.arguments()))

    def test_relative_paths_are_rejected(self):
        arguments = self.arguments()
        arguments["server_path"] = Path("server.py")
        with self.assertRaisesRegex(ValueError, "absolute"):
            build_stdio_server_config(**arguments)

    def test_missing_python_is_rejected(self):
        arguments = self.arguments()
        arguments["python_executable"] = self.root / "missing-python.exe"
        with self.assertRaisesRegex(ValueError, "Python executable"):
            build_stdio_server_config(**arguments)

    def test_wrong_server_filename_is_rejected(self):
        other = self.root / "app.py"
        other.write_text("pass\n", encoding="utf-8")
        arguments = self.arguments()
        arguments["server_path"] = other
        with self.assertRaisesRegex(ValueError, "server.py"):
            build_stdio_server_config(**arguments)

    def test_missing_workspace_is_rejected(self):
        arguments = self.arguments()
        arguments["workspace_root"] = self.root / "missing"
        with self.assertRaisesRegex(ValueError, "Workspace folder"):
            build_stdio_server_config(**arguments)


if __name__ == "__main__":
    unittest.main()
