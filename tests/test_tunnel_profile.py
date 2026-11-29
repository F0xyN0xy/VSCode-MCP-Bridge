"""Tests for safe tunnel-client profile generation."""

import tempfile
import unittest
from pathlib import Path

from bridge_manager.config import AppConfig
from bridge_manager.profile import build_profile, write_profile


class TunnelProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = self.root / "Coding"
        self.workspace.mkdir()
        self.server = self.root / "project folder" / "server.py"
        self.server.parent.mkdir()
        self.server.write_text("pass\n", encoding="utf-8")
        self.python = self.root / "Python 3" / "python.exe"
        self.python.parent.mkdir()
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

    def tearDown(self):
        self.temp.cleanup()

    def test_profile_uses_environment_reference_not_secret(self):
        profile = build_profile(self.config)
        self.assertIn("api_key: env:CONTROL_PLANE_API_KEY", profile)
        self.assertNotIn("sk-", profile)
        self.assertIn("channel: main", profile)
        self.assertIn("server.py", profile)
        self.assertIn("mcp_launcher.py", profile)
        self.assertIn('\\"-s\\"', profile)
        self.assertIn("listen_addr: 127.0.0.1:0", profile)

    def test_profile_quotes_paths_with_spaces(self):
        profile = build_profile(self.config)
        self.assertIn("project folder", profile)
        self.assertIn("Python 3", profile)
        self.assertIn("C:/", profile)
        self.assertNotIn("C:\\\\", profile)

    def test_profile_is_written_to_requested_path(self):
        target = self.root / "profiles" / "bridge.yaml"
        write_profile(self.config, target)
        self.assertTrue(target.is_file())
        self.assertIn("tunnel_id:", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
