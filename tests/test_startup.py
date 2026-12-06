"""Tests for Windows startup command construction."""

import unittest
from pathlib import Path
from unittest.mock import patch

from bridge_manager.startup import startup_command


class StartupCommandTests(unittest.TestCase):
    @patch("sys.frozen", True, create=True)
    @patch("sys.executable", r"C:\Program Files\VSCode MCP Bridge\VSCodeMCPBridge.exe")
    def test_frozen_command_uses_manager_executable(self):
        self.assertEqual(
            startup_command(Path.cwd()),
            r'"C:\Program Files\VSCode MCP Bridge\VSCodeMCPBridge.exe"',
        )

    @patch("sys.frozen", False, create=True)
    @patch("sys.executable", r"C:\Python\python.exe")
    def test_source_command_sets_project_path_before_import(self):
        command = startup_command(Path("C:/Coding/VSCode-MCP-Bridge"))
        self.assertIn("bridge_manager.desktop", command)
        # Windows command-line quoting escapes the backslashes inside -c code.
        self.assertIn(r"C:\\Coding\\VSCode-MCP-Bridge", command)
        self.assertIn("-c", command)


if __name__ == "__main__":
    unittest.main()
