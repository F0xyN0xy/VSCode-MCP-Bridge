"""Tests for automatic detection of bundled Windows runtime components."""

import tempfile
import unittest
from pathlib import Path

from bridge_manager.wizard import _find_bundled_components


class BundledComponentDetectionTests(unittest.TestCase):
    def test_detects_complete_packaged_runtime(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            server = root / "server" / "server.py"
            python = root / "runtime" / "python.exe"
            tunnel = root / "tunnel-client.exe"
            cloudflared = root / "cloudflared.exe"
            for path in (server, python, tunnel, cloudflared):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test")
            for name in (
                "activity_log.py", "tool_errors.py", "git_tools.py",
                "git_workflow_tools.py", "vscode_diagnostics.py",
            ):
                (server.parent / name).write_text("# test dependency", encoding="utf-8")

            self.assertEqual(
                _find_bundled_components(root),
                (server, python, tunnel),
            )

    def test_does_not_mark_server_with_missing_dependency_as_bundled(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for relative in (
                "server/server.py",
                "runtime/python.exe",
                "tunnel-client.exe",
                "cloudflared.exe",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test")

            self.assertIsNone(_find_bundled_components(root))


    def test_does_not_mark_partial_runtime_as_bundled(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "server").mkdir()
            (root / "server" / "server.py").write_text("pass", encoding="utf-8")
            (root / "runtime").mkdir()
            (root / "runtime" / "python.exe").write_bytes(b"test")

            self.assertIsNone(_find_bundled_components(root))


if __name__ == "__main__":
    unittest.main()
