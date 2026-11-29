"""Tests that the MCP launcher does not forward tunnel secrets."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge_manager import mcp_launcher


class McpLauncherTests(unittest.TestCase):
    def test_removes_control_plane_keys_before_running_server(self):
        with tempfile.TemporaryDirectory() as temporary:
            server = Path(temporary) / "server.py"
            server.write_text("pass\n", encoding="utf-8")
            old_argv = sys.argv
            old_control_key = os.environ.get("CONTROL_PLANE_API_KEY")
            old_openai_key = os.environ.get("OPENAI_API_KEY")
            secret_names = (
                "OPENAI_ADMIN_KEY",
                "ANTHROPIC_API_KEY",
                "GITHUB_TOKEN",
                "AWS_SECRET_ACCESS_KEY",
                "GOOGLE_APPLICATION_CREDENTIALS",
            )
            old_secrets = {name: os.environ.get(name) for name in secret_names}
            try:
                sys.argv = ["mcp_launcher.py", str(server)]
                os.environ["CONTROL_PLANE_API_KEY"] = "test-runtime-secret"
                os.environ["OPENAI_API_KEY"] = "test-fallback-secret"
                os.environ["OPENAI_ADMIN_KEY"] = "test-admin-secret"
                os.environ["ANTHROPIC_API_KEY"] = "test-anthropic-secret"
                os.environ["GITHUB_TOKEN"] = "test-github-token"
                os.environ["AWS_SECRET_ACCESS_KEY"] = "test-aws-secret"
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = (
                    "C:/private/credentials.json"
                )
                with patch("bridge_manager.mcp_launcher.runpy.run_path") as run_path:
                    mcp_launcher.main()
                self.assertNotIn("CONTROL_PLANE_API_KEY", os.environ)
                self.assertNotIn("OPENAI_API_KEY", os.environ)
                for name in secret_names:
                    self.assertNotIn(name, os.environ)
                run_path.assert_called_once_with(
                    str(server.resolve()), run_name="__main__"
                )
            finally:
                sys.argv = old_argv
                if old_control_key is None:
                    os.environ.pop("CONTROL_PLANE_API_KEY", None)
                else:
                    os.environ["CONTROL_PLANE_API_KEY"] = old_control_key
                if old_openai_key is None:
                    os.environ.pop("OPENAI_API_KEY", None)
                else:
                    os.environ["OPENAI_API_KEY"] = old_openai_key
                for name, old_value in old_secrets.items():
                    if old_value is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = old_value


if __name__ == "__main__":
    unittest.main()
