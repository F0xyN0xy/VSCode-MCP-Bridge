"""Tests for the desktop agent activity presentation."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge_manager.desktop import DesktopManager
from bridge_manager.wizard import SetupWizard


class DesktopActivityTests(unittest.TestCase):
    def test_activity_rows_show_tool_context_outcome_and_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            log_dir = Path(directory) / "logs"
            log_dir.mkdir()
            path = log_dir / "agent-activity.jsonl"
            path.write_text(json.dumps({
                "timestamp": "2026-12-06T17:00:00+01:00",
                "kind": "tool",
                "tool": "git_status",
                "arguments": {"project": "KitaWatch"},
                "outcome": "success",
                "duration_ms": 42,
                "result": {"branch": "main"},
            }) + "\n", encoding="utf-8")

            with patch.object(SetupWizard, "_app_directory", return_value=Path(directory)):
                manager = DesktopManager.__new__(DesktopManager)
                rows = manager._read_agent_activity()

        self.assertIn("TOOL  git_status", rows[0])
        self.assertIn("project=KitaWatch", rows[0])
        self.assertIn("branch=main", rows[0])
        self.assertIn("42 ms", rows[0])

    def test_activity_rows_include_search_query_and_deduplicate_result_context(self):
        with tempfile.TemporaryDirectory() as directory:
            log_dir = Path(directory) / "logs"
            log_dir.mkdir()
            path = log_dir / "agent-activity.jsonl"
            path.write_text(json.dumps({
                "timestamp": "2026-12-06T17:00:00+01:00",
                "kind": "tool",
                "tool": "search_text",
                "arguments": {
                    "project": "VSCode-MCP-Bridge",
                    "query": "activity log formatter",
                    "max_results": 100,
                },
                "outcome": "success",
                "duration_ms": 31,
                "result": {
                    "project": "VSCode-MCP-Bridge",
                    "result_count": 8,
                    "truncated": False,
                },
            }) + "\n", encoding="utf-8")

            with patch.object(SetupWizard, "_app_directory", return_value=Path(directory)):
                manager = DesktopManager.__new__(DesktopManager)
                rows = manager._read_agent_activity()

        self.assertIn("query=activity log formatter", rows[0])
        self.assertIn("result_count=8", rows[0])
        self.assertNotIn("project=VSCode-MCP-Bridge · project=VSCode-MCP-Bridge", rows[0])
        self.assertIn("31 ms", rows[0])

    def test_failed_activity_row_does_not_show_success_result_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            log_dir = Path(directory) / "logs"
            log_dir.mkdir()
            path = log_dir / "agent-activity.jsonl"
            path.write_text(json.dumps({
                "timestamp": "2026-12-06T17:00:00+01:00",
                "kind": "tool",
                "tool": "read_file",
                "arguments": {"project": "VSCode-MCP-Bridge", "path": "missing.py"},
                "outcome": "error",
                "duration_ms": 1,
                "error_type": "ToolError",
                "error": "The requested path does not exist.",
                "result": {"path": "missing.py"},
            }) + "\n", encoding="utf-8")

            with patch.object(SetupWizard, "_app_directory", return_value=Path(directory)):
                manager = DesktopManager.__new__(DesktopManager)
                rows = manager._read_agent_activity()

        self.assertIn("✕ failed", rows[0])
        self.assertIn("The requested path does not exist.", rows[0])
        self.assertEqual(rows[0].count("path=missing.py"), 1)

    def test_recent_tool_errors_are_detected_for_issue_reporting(self):
        with tempfile.TemporaryDirectory() as directory:
            log_dir = Path(directory) / "logs"
            log_dir.mkdir()
            (log_dir / "agent-activity.jsonl").write_text(
                json.dumps({"kind": "tool", "outcome": "error"}) + "\n",
                encoding="utf-8",
            )
            with patch.object(SetupWizard, "_app_directory", return_value=Path(directory)):
                manager = SetupWizard.__new__(SetupWizard)
                self.assertTrue(manager._has_recent_activity_errors())


    def test_malformed_records_are_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            log_dir = Path(directory) / "logs"
            log_dir.mkdir()
            (log_dir / "agent-activity.jsonl").write_text("[]\nnot-json\n", encoding="utf-8")

            with patch.object(SetupWizard, "_app_directory", return_value=Path(directory)):
                manager = DesktopManager.__new__(DesktopManager)
                rows = manager._read_agent_activity()

        self.assertEqual(len(rows), 2)
        self.assertTrue(all("invalid activity record" in row for row in rows))


if __name__ == "__main__":
    unittest.main()
