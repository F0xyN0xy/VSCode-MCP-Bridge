"""Tests for the privacy-conscious agent activity log."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from activity_log import activity_logged, record_manager_event


class ActivityLogTests(unittest.TestCase):
    def test_tool_activity_records_safe_context_and_result(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "activity.jsonl"

            @activity_logged
            def write_file(project, path, content, overwrite=False):
                return {
                    "status": "created",
                    "project": project,
                    "path": path,
                    "content": content,
                }

            with patch.dict(os.environ, {"MCP_ACTIVITY_LOG": str(log_path)}):
                write_file("KitaWatch", "src/main.py", "private file contents")

            event = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(event["kind"], "tool")
            self.assertEqual(event["tool"], "write_file")
            self.assertEqual(event["outcome"], "success")
            self.assertEqual(event["arguments"], {
                "project": "KitaWatch",
                "path": "src/main.py",
            })
            self.assertEqual(event["result"]["status"], "created")
            self.assertNotIn("content", json.dumps(event))
            self.assertIn("duration_ms", event)

    def test_search_query_is_recorded_redacted_and_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "activity.jsonl"

            @activity_logged
            def search_text(project, query, max_results=100):
                return {"result_count": 2}

            long_query = "find references " + ("x" * 300)
            with patch.dict(os.environ, {"MCP_ACTIVITY_LOG": str(log_path)}):
                search_text("VSCode-MCP-Bridge", long_query)
                search_text("VSCode-MCP-Bridge", "find api_key=secret-value")

            events = [
                json.loads(line)
                for line in log_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(events), 2)
            self.assertLessEqual(len(events[0]["arguments"]["query"]), 160)
            self.assertNotIn("secret-value", json.dumps(events[1]))
            self.assertEqual(events[0]["arguments"]["max_results"], 100)

    def test_failed_tool_is_recorded_and_exception_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "activity.jsonl"

            @activity_logged
            def failing_tool(project):
                raise ValueError("Invalid project")

            with patch.dict(os.environ, {"MCP_ACTIVITY_LOG": str(log_path)}):
                with self.assertRaisesRegex(ValueError, "Invalid project"):
                    failing_tool("missing-project")

            event = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(event["outcome"], "error")
            self.assertEqual(event["error_type"], "ValueError")
            self.assertEqual(event["error"], "Invalid project")

    def test_sensitive_values_are_redacted(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "activity.jsonl"
            with patch.dict(os.environ, {"MCP_ACTIVITY_LOG": str(log_path)}):
                record_manager_event(
                    "Operation failed",
                    outcome="error",
                    detail="api_key=sk-example-secret-value",
                )
            raw = log_path.read_text(encoding="utf-8")
            self.assertNotIn("sk-example-secret-value", raw)
            self.assertIn("[REDACTED]", raw)

    def test_logging_failure_does_not_break_tool_execution(self):
        @activity_logged
        def successful_tool():
            return {"status": "ok"}

        with patch.dict(os.environ, {"MCP_ACTIVITY_LOG": "blocked/activity.jsonl"}):
            with patch("activity_log.Path.mkdir", side_effect=OSError("blocked")):
                self.assertEqual(successful_tool(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
