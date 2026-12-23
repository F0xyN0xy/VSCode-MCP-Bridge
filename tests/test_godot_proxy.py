"""Tests for the optional Godot MCP proxy."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp import StdioServerParameters
from mcp.server.mcpserver.exceptions import ToolError


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from godot_proxy import (
    _discover_godot_tools,
    _forward_godot_tool,
    _load_godot_parameters,
)


class FakeClient:
    def __init__(self, *, server):
        self.server = server
        self.called = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def list_tools(self):
        return SimpleNamespace(
            tools=[
                SimpleNamespace(
                    name="godot_get_version",
                    model_dump=lambda **_kwargs: {
                        "name": "godot_get_version",
                        "description": "Get the editor version.",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                )
            ]
        )

    async def call_tool(self, name, arguments):
        self.called = (name, arguments)
        return SimpleNamespace(
            model_dump=lambda **_kwargs: {
                "content": [{"type": "text", "text": "Godot 4.8"}],
                "isError": False,
            }
        )


class GodotProxyConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / ".vscode").mkdir()
        self.server_exe = self.root / "godot-mcp.exe"
        self.godot_exe = self.root / "godot.exe"
        self.server_exe.write_bytes(b"test executable placeholder")
        self.godot_exe.write_bytes(b"test executable placeholder")
        self.config_path = self.root / ".vscode" / "mcp.json"
        self.write_config()

    def tearDown(self):
        self.temp.cleanup()

    def write_config(self, **overrides):
        entry = {
            "command": str(self.server_exe),
            "args": [],
            "cwd": "${workspaceFolder}",
            "env": {"GODOT_PATH": str(self.godot_exe)},
        }
        entry.update(overrides)
        self.config_path.write_text(
            json.dumps({"servers": {"godot": entry}}),
            encoding="utf-8",
        )

    def load(self):
        return _load_godot_parameters(
            "test-project",
            lambda _project: self.root,
            lambda base, relative: (base / relative).resolve(strict=True),
        )

    def test_loads_valid_project_configuration(self):
        parameters = self.load()
        self.assertIsInstance(parameters, StdioServerParameters)
        self.assertEqual(parameters.command, str(self.server_exe.resolve()))
        self.assertEqual(parameters.cwd, str(self.root))
        self.assertEqual(parameters.env, {"GODOT_PATH": str(self.godot_exe)})

    def test_rejects_missing_godot_entry(self):
        self.config_path.write_text('{"servers": {}}', encoding="utf-8")
        with self.assertRaises(ToolError):
            self.load()

    def test_rejects_relative_command(self):
        self.write_config(command="godot-mcp.exe")
        with self.assertRaises(ToolError):
            self.load()

    def test_rejects_nonexistent_command(self):
        self.write_config(command=str(self.root / "missing.exe"))
        with self.assertRaises(ToolError):
            self.load()

    def test_rejects_unapproved_environment_variables(self):
        self.write_config(env={
            "GODOT_PATH": str(self.godot_exe),
            "EXTRA_SECRET": "not-forwarded",
        })
        with self.assertRaises(ToolError):
            self.load()

    def test_rejects_working_directory_outside_project(self):
        outside = self.root.parent
        self.write_config(cwd=str(outside))
        with self.assertRaises(ToolError):
            self.load()


class GodotProxyForwardingTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovers_tools_from_server(self):
        parameters = StdioServerParameters(command="godot-mcp.exe")
        with patch("godot_proxy.Client", FakeClient):
            tools = await _discover_godot_tools(parameters)
        self.assertEqual([tool["name"] for tool in tools], ["godot_get_version"])

    async def test_forwards_only_a_discovered_tool(self):
        parameters = StdioServerParameters(command="godot-mcp.exe")
        with patch("godot_proxy.Client", FakeClient):
            result = await _forward_godot_tool(
                parameters,
                "godot_get_version",
                {},
            )
        self.assertFalse(result["isError"])

    async def test_rejects_unknown_tool_name(self):
        parameters = StdioServerParameters(command="godot-mcp.exe")
        with patch("godot_proxy.Client", FakeClient):
            with self.assertRaises(ToolError):
                await _forward_godot_tool(parameters, "not_a_tool", {})


if __name__ == "__main__":
    unittest.main()
