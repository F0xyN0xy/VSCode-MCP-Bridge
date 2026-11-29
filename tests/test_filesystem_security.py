"""Regression tests for filesystem link and junction detection."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# server.py resolves its workspace at import time. Give the module a private,
# temporary workspace so importing it never depends on the user's real folder.
_workspace = tempfile.TemporaryDirectory()
with patch.dict(os.environ, {"MCP_WORKSPACE_ROOT": _workspace.name}):
    import server


class FilesystemLinkDetectionTests(unittest.TestCase):
    def test_regular_directory_is_not_a_link_or_junction(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.assertFalse(server.is_link_or_junction(directory))

    @unittest.skipUnless(os.name == "nt", "Windows path aliases are Windows-only.")
    def test_windows_path_aliases_are_rejected(self):
        invalid_paths = (
            "C:drive-relative.txt",
            r"\rooted-without-drive.txt",
            "secret.env::$DATA",
            "NUL.txt",
        )
        for raw_path in invalid_paths:
            with self.subTest(path=raw_path):
                with self.assertRaises(ValueError):
                    server.validate_relative_path(raw_path, Path(raw_path))
                with self.assertRaises(ValueError):
                    server.resolve_inside(server.WORKSPACE_ROOT, raw_path)
                with self.assertRaises(ValueError):
                    server.resolve_write_target(server.WORKSPACE_ROOT, raw_path)

    @unittest.skipUnless(os.name == "nt", "Windows junctions are Windows-only.")
    def test_junction_detected_from_reparse_attribute_without_path_api(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "target"
            junction = root / "junction"
            target.mkdir()
            (target / "outside.txt").write_text("outside", encoding="utf-8")

            created = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junction), str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if created.returncode != 0:
                self.skipTest(
                    "Could not create a Windows directory junction: "
                    f"{created.stderr or created.stdout}"
                )

            try:
                # Simulate Python versions where Path.is_junction() is absent,
                # and also prove the fallback does not rely on that API.
                with patch.object(
                    Path, "is_junction", return_value=False, create=True
                ):
                    self.assertTrue(server.is_link_or_junction(junction))
                    # Test the actual recursive traversal too, not only the
                    # low-level detector. This is the regression that caught
                    # the original search_files leak.
                    discovered = list(server.iter_project_files(root))
                    self.assertNotIn(
                        junction / "outside.txt",
                        discovered,
                        "Recursive file traversal entered a directory junction.",
                    )
            finally:
                junction.rmdir()


if __name__ == "__main__":
    unittest.main()
