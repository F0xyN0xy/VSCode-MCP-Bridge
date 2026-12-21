"""Tests for the local VS Code editor IPC and background-edit fallback."""

import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

import vscode_editor


class VSCodeEditorTests(unittest.TestCase):
    def test_workspace_key_is_stable_and_case_insensitive(self):
        with tempfile.TemporaryDirectory() as root:
            first = Path(root) / "Project"
            second = Path(root) / "project"
            self.assertEqual(
                vscode_editor.workspace_key(first),
                vscode_editor.workspace_key(second),
            )

    def test_status_reports_fresh_focused_workspace(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Path(root) / "Project"
            workspace.mkdir()
            editor_root = Path(root) / "editor"
            status_dir = editor_root / "status"
            status_dir.mkdir(parents=True)
            status_file = status_dir / f"{vscode_editor.workspace_key(workspace)}.json"
            status_file.write_text(json.dumps({
                "workspace": str(workspace.resolve()),
                "focused": True,
                "updated_at": time.time(),
            }), encoding="utf-8")
            with patch.object(vscode_editor, "editor_directory", return_value=editor_root):
                status = vscode_editor._read_editor_status(workspace)
            self.assertTrue(status["available"])
            self.assertTrue(status["focused"])
            self.assertEqual(status["status"], "connected")

    def test_status_treats_old_snapshot_as_disconnected(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Path(root) / "Project"
            workspace.mkdir()
            editor_root = Path(root) / "editor"
            status_dir = editor_root / "status"
            status_dir.mkdir(parents=True)
            status_file = status_dir / f"{vscode_editor.workspace_key(workspace)}.json"
            status_file.write_text(json.dumps({
                "workspace": str(workspace.resolve()),
                "focused": True,
                "updated_at": time.time() - 30,
            }), encoding="utf-8")
            with patch.object(vscode_editor, "editor_directory", return_value=editor_root):
                status = vscode_editor._read_editor_status(workspace)
            self.assertFalse(status["available"])
            self.assertFalse(status["focused"])
            self.assertEqual(status["status"], "stale")

    def test_background_write_creates_file_atomically(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "generated.py"
            result = vscode_editor._write_background(target, "print('hello')\n", False, lambda _path: False)
            self.assertEqual(result["status"], "written")
            self.assertEqual(result["mode"], "api")
            self.assertEqual(target.read_text(encoding="utf-8"), "print('hello')\n")

    def test_background_write_requires_overwrite_for_existing_file(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "existing.py"
            target.write_text("original\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "overwrite=true"):
                vscode_editor._write_background(target, "replacement\n", False, lambda _path: False)
            self.assertEqual(target.read_text(encoding="utf-8"), "original\n")

    def test_background_write_replaces_existing_file_when_allowed(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "existing.py"
            target.write_text("original\n", encoding="utf-8")
            result = vscode_editor._write_background(target, "replacement\n", True, lambda _path: False)
            self.assertEqual(result["status"], "written")
            self.assertEqual(target.read_text(encoding="utf-8"), "replacement\n")


if __name__ == "__main__":
    unittest.main()
