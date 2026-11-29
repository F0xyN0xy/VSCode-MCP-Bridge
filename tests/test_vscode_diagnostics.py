"""Tests for the VS Code diagnostics snapshot reader."""

import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import vscode_diagnostics


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "Coding"
        self.project_root = self.root / "Demo"
        self.project_root.mkdir(parents=True)
        self.appdata = Path(self.temp.name) / "AppData"
        self.diagnostics_dir = self.appdata / "VSCodeMCPBridge" / "diagnostics"
        self.diagnostics_dir.mkdir(parents=True)
        env_patch = patch.dict(os.environ, {"APPDATA": str(self.appdata)})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def write_snapshot(self, workspace=None, generated_at=None, diagnostics=None):
        data = {
            "schema_version": 1,
            "workspace": str(workspace or self.project_root),
            "generated_at": generated_at or datetime.now(timezone.utc).isoformat(),
            "diagnostics": diagnostics if diagnostics is not None else [
                {
                    "severity": "error",
                    "path": "src/main.py",
                    "range": {"start_line": 4, "start_character": 2, "end_line": 4, "end_character": 8},
                    "message": "NameError: missing_name",
                    "source": "Pylance",
                    "code": "reportUndefinedVariable",
                },
                {
                    "severity": "warning",
                    "path": "src/other.py",
                    "range": {"start_line": 2, "start_character": 1, "end_line": 2, "end_character": 5},
                    "message": "Unused import",
                    "source": "Pylance",
                    "code": "reportUnusedImport",
                },
            ],
        }
        (self.diagnostics_dir / "Demo.json").write_text(json.dumps(data), encoding="utf-8")

    def test_missing_snapshot_is_reported(self):
        result = vscode_diagnostics._load_snapshot("Demo", self.project_root)
        self.assertFalse(result["available"])
        self.assertEqual(result["status"], "not_available")

    def test_current_snapshot_counts_and_messages(self):
        self.write_snapshot()
        result = vscode_diagnostics._load_snapshot("Demo", self.project_root)
        self.assertTrue(result["available"])
        self.assertEqual(result["counts"]["error"], 1)
        self.assertEqual(result["counts"]["warning"], 1)
        self.assertEqual(result["diagnostics"][0]["source"], "Pylance")

    def test_workspace_mismatch_is_not_exposed(self):
        other = self.root / "Other"
        other.mkdir()
        self.write_snapshot(workspace=other)
        result = vscode_diagnostics._load_snapshot("Demo", self.project_root)
        self.assertEqual(result["status"], "workspace_mismatch")
        self.assertEqual(result["diagnostics"], [])

    def test_old_snapshot_is_marked_stale(self):
        old = datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat()
        self.write_snapshot(generated_at=old)
        result = vscode_diagnostics._load_snapshot("Demo", self.project_root)
        self.assertTrue(result["stale"])
        self.assertEqual(result["status"], "stale")

    def test_severity_filter_returns_only_matching_diagnostics(self):
        self.write_snapshot()
        result = vscode_diagnostics.get_vscode_diagnostics(
            lambda _name: self.project_root, "Demo", severity="error"
        )
        self.assertEqual(result["result_count"], 1)
        self.assertEqual(result["diagnostics"][0]["severity"], "error")

    def test_invalid_severity_is_rejected(self):
        with self.assertRaises(ValueError):
            vscode_diagnostics.get_vscode_diagnostics(
                lambda _name: self.project_root, "Demo", severity="critical"
            )

    @unittest.skipUnless(os.name == "nt", "Windows junctions are Windows-only.")
    def test_junctioned_diagnostics_directory_is_rejected(self):
        external = self.root / "external-diagnostics"
        external.mkdir()
        self.diagnostics_dir.rmdir()

        created = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(self.diagnostics_dir), str(external)],
            capture_output=True,
            text=True,
            check=False,
        )
        if created.returncode != 0:
            self.diagnostics_dir.mkdir()
            self.skipTest(
                "Could not create a diagnostics-directory junction: "
                f"{created.stderr or created.stdout}"
            )

        try:
            (external / "Demo.json").write_text(
                json.dumps({
                    "workspace": str(self.project_root),
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "diagnostics": [],
                }),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "junctions"):
                vscode_diagnostics._load_snapshot("Demo", self.project_root)
        finally:
            self.diagnostics_dir.rmdir()
            self.diagnostics_dir.mkdir()

    def test_invalid_json_is_rejected(self):
        (self.diagnostics_dir / "Demo.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            vscode_diagnostics._load_snapshot("Demo", self.project_root)

    def test_symlink_snapshot_is_rejected(self):
        target = self.diagnostics_dir / "real.json"
        target.write_text("{}", encoding="utf-8")
        link = self.diagnostics_dir / "Demo.json"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable in this environment.")
        with self.assertRaises(ValueError):
            vscode_diagnostics._load_snapshot("Demo", self.project_root)


if __name__ == "__main__":
    unittest.main()
