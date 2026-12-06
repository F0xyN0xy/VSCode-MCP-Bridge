"""Tests for tunnel-client process configuration."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bridge_manager.config import AppConfig
from bridge_manager.runtime import RuntimeManager


class RuntimeManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = self.root / "Coding"
        self.workspace.mkdir()
        self.server = self.root / "server.py"
        self.server.write_text("pass\n", encoding="utf-8")
        self.python = self.root / "python.exe"
        self.python.write_bytes(b"test")
        self.tunnel = self.root / "tunnel-client.exe"
        self.tunnel.write_bytes(b"test")
        self.config = AppConfig(
            tunnel_id="tunnel_0123456789abcdef0123456789abcdef",
            workspace_root=str(self.workspace),
            server_path=str(self.server),
            python_executable=str(self.python),
            tunnel_client_path=str(self.tunnel),
        )
        self.manager = RuntimeManager(self.config, self.root / "app")

    def tearDown(self):
        self.manager.stop()
        self.temp.cleanup()

    @patch("bridge_manager.runtime.write_profile")
    @patch("bridge_manager.runtime.read_runtime_key", return_value="runtime-test-key")
    @patch("bridge_manager.runtime.subprocess.run")
    def test_doctor_uses_supported_config_flag_and_workspace(self, run, _key, _profile):
        run.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="ok")
        with patch.dict(
            "os.environ", {"ANTHROPIC_API_KEY": "unrelated-secret"}
        ):
            result = self.manager.doctor()
        args, kwargs = run.call_args
        self.assertEqual(result.returncode, 0)
        self.assertEqual(args[0][1:3], ["doctor", "--config"])
        self.assertEqual(args[0][-1], "--explain")
        self.assertEqual(kwargs["env"]["MCP_WORKSPACE_ROOT"], str(self.workspace))
        self.assertEqual(kwargs["env"]["CONTROL_PLANE_API_KEY"], "runtime-test-key")
        self.assertNotIn("OPENAI_ADMIN_KEY", kwargs["env"])
        self.assertNotIn("ANTHROPIC_API_KEY", kwargs["env"])

    @patch("bridge_manager.runtime.write_profile")
    @patch("bridge_manager.runtime.read_runtime_key", return_value="runtime-test-key")
    @patch("bridge_manager.runtime.subprocess.Popen")
    def test_stop_then_start_launches_a_fresh_tunnel_process(self, popen, _key, _profile):
        first_process = Mock()
        first_process.poll.return_value = None
        second_process = Mock()
        second_process.poll.return_value = None
        popen.side_effect = [first_process, second_process]

        self.manager.start()
        self.assertTrue(self.manager.is_running)
        self.manager.stop()
        self.assertFalse(self.manager.is_running)
        self.manager.start()

        self.assertEqual(popen.call_count, 2)
        first_process.terminate.assert_called_once()
        self.assertTrue(self.manager.is_running)

    @patch("bridge_manager.runtime.write_profile")
    @patch("bridge_manager.runtime.read_runtime_key", return_value="runtime-test-key")
    @patch("bridge_manager.runtime.subprocess.Popen")
    def test_start_uses_profile_file_and_workspace(self, popen, _key, _profile):
        process = Mock()
        process.poll.return_value = None
        popen.return_value = process

        with patch.dict(
            "os.environ", {"AWS_SECRET_ACCESS_KEY": "unrelated-secret"}
        ):
            self.manager.start()

        args, kwargs = popen.call_args
        self.assertEqual(args[0][1:3], ["run", "--profile-file"])
        self.assertEqual(kwargs["env"]["MCP_WORKSPACE_ROOT"], str(self.workspace))
        self.assertEqual(
            kwargs["env"]["MCP_ACTIVITY_LOG"],
            str(self.root / "app" / "logs" / "agent-activity.jsonl"),
        )
        self.assertEqual(kwargs["env"]["CONTROL_PLANE_API_KEY"], "runtime-test-key")
        self.assertNotIn("OPENAI_ADMIN_KEY", kwargs["env"])
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", kwargs["env"])
        self.assertTrue(self.manager.is_running)


if __name__ == "__main__":
    unittest.main()
