"""Tests for the public command-line interface."""

import contextlib
import io
import json
import tempfile
import unittest
from argparse import Namespace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from bridge_manager import cli
from bridge_manager.config import AppConfig
from bridge_manager.runtime import inspect_external_process


class CliTests(unittest.TestCase):
    def test_version_json_is_machine_readable(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main(["version", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["application"], "VS Code MCP Bridge")
        self.assertIn("version", payload)

    def test_config_payload_does_not_expose_credentials(self):
        config = AppConfig(
            tunnel_id="tunnel_example",
            workspace_root="C:/Coding",
            server_path="C:/Bridge/server.py",
            python_executable="C:/Python/python.exe",
            tunnel_client_path="C:/Bridge/tunnel-client.exe",
        )
        payload = cli._config_payload(config)
        self.assertNotIn("api_key", payload)
        self.assertNotIn("runtime_key", payload)

    def test_logs_rejects_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.log"
            args = Namespace(path=str(missing), lines=10, json=False, follow=False)
            with self.assertRaisesRegex(RuntimeError, "does not exist"):
                cli.command_logs(args)

    def test_logs_returns_only_requested_trailing_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bridge.log"
            path.write_text("one\ntwo\nthree\n", encoding="utf-8")
            output = io.StringIO()
            args = Namespace(
                path=str(path), lines=2, json=False, follow=False,
                level=None, since=None,
            )
            with contextlib.redirect_stdout(output):
                result = cli.command_logs(args)
            self.assertEqual(result, 0)
            self.assertEqual(output.getvalue(), "two\nthree\n")

    def test_log_level_filter_keeps_matching_severity(self):
        self.assertFalse(cli._matches_log_filters("INFO request forwarded", "WARNING", None))
        self.assertTrue(cli._matches_log_filters("WARNING retrying request", "WARNING", None))
        self.assertTrue(cli._matches_log_filters("plain message without level", "ERROR", None))

    def test_since_filter_uses_tunnel_client_timestamp(self):
        since = datetime(2026, 12, 6, 16, 0, 0)
        self.assertFalse(
            cli._matches_log_filters("2026/12/06 15:59:59 INFO old", None, since)
        )
        self.assertTrue(
            cli._matches_log_filters("2026/12/06 16:00:00 INFO current", None, since)
        )

    def test_invalid_since_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "ISO-8601"):
            cli._parse_since("not-a-date")

    def test_parser_exposes_status_command(self):
        with patch.object(cli, "command_status") as handler:
            args = cli.build_parser().parse_args(["status", "--json"])
            self.assertEqual(args.command, "status")
            self.assertTrue(args.json)
            self.assertIs(args.handler, handler)

    def test_parser_exposes_log_follow_and_filters(self):
        args = cli.build_parser().parse_args([
            "logs", "--follow", "--level", "ERROR",
            "--since", "2026-12-06T16:00:00",
        ])
        self.assertTrue(args.follow)
        self.assertEqual(args.level, "ERROR")
        self.assertEqual(args.since, "2026-12-06T16:00:00")

    def test_process_status_is_unknown_before_manager_registers(self):
        with tempfile.TemporaryDirectory() as directory:
            result = inspect_external_process(Path(directory))
        self.assertEqual(result["state"], "unknown")
        self.assertIsNone(result["pid"])

    def test_process_status_reads_explicit_stopped_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tunnel-process.json"
            path.write_text(json.dumps({
                "state": "stopped", "pid": 1234,
                "detail": "Stopped by test",
            }), encoding="utf-8")
            result = inspect_external_process(Path(directory))
        self.assertEqual(result["state"], "stopped")
        self.assertEqual(result["pid"], 1234)


if __name__ == "__main__":
    unittest.main()
