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
            try:
                sys.argv = ["mcp_launcher.py", str(server)]
                os.environ["CONTROL_PLANE_API_KEY"] = "test-runtime-secret"
                os.environ["OPENAI_API_KEY"] = "test-fallback-secret"
                with patch("bridge_manager.mcp_launcher.runpy.run_path") as run_path:
                    mcp_launcher.main()
                self.assertNotIn("CONTROL_PLANE_API_KEY", os.environ)
                self.assertNotIn("OPENAI_API_KEY", os.environ)
                run_path.assert_called_once_with(str(server.resolve()), run_name="__main__")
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


if __name__ == "__main__":
    unittest.main()
