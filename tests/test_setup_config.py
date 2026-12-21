"""Unit tests for setup configuration validation and persistence."""

import json
import tempfile
import unittest
from typing import Any
from pathlib import Path

from bridge_manager.config import AppConfig, load_config, save_config


class SetupConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.server = self.root / "server.py"
        self.server.write_text("pass\n", encoding="utf-8")
        self.python = self.root / "python.exe"
        self.python.write_bytes(b"test")
        self.tunnel = self.root / "tunnel-client.exe"
        self.tunnel.write_bytes(b"test")
        self.config_path = self.root / "app" / "config.json"

    def tearDown(self):
        self.temp.cleanup()

    def make_config(self, **overrides):
        values: dict[str, Any] = {
            "tunnel_id": "tunnel_0123456789abcdef0123456789abcdef",
            "workspace_root": str(self.workspace),
            "server_path": str(self.server),
            "python_executable": str(self.python),
            "tunnel_client_path": str(self.tunnel),
        }
        values.update(overrides)
        return AppConfig(**values)

    def test_valid_config_round_trips_without_secret_field(self):
        config = self.make_config()
        save_config(config, self.config_path)
        loaded = load_config(self.config_path)
        self.assertEqual(config, loaded)
        payload = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertNotIn("api_key", payload)
        self.assertNotIn("runtime_key", payload)

    def test_invalid_tunnel_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Tunnel ID format"):
            self.make_config(tunnel_id="tunnel_not-a-real-id").validate()

    def test_relative_paths_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "absolute"):
            self.make_config(server_path="server.py").validate()

    def test_missing_component_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.make_config(tunnel_client_path=str(self.root / "missing.exe")).validate()

    def test_saved_config_still_rejects_missing_files_by_default(self):
        save_config(self.make_config(), self.config_path)
        self.tunnel.unlink()

        with self.assertRaisesRegex(ValueError, "does not exist"):
            load_config(self.config_path)

    def test_packaged_migration_still_requires_workspace_directory(self):
        save_config(self.make_config(), self.config_path)
        self.workspace.rmdir()

        with self.assertRaisesRegex(ValueError, "Workspace folder does not exist"):
            load_config(self.config_path, require_files=False)

    def test_existing_paths_can_be_ignored_during_packaged_migration(self):
        save_config(self.make_config(), self.config_path)
        self.server.unlink()
        self.python.unlink()
        self.tunnel.unlink()

        loaded = load_config(self.config_path, require_files=False)

        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.tunnel_id, "tunnel_0123456789abcdef0123456789abcdef")
        self.assertEqual(loaded.server_path, str(self.server))

    def test_profile_name_is_constrained(self):
        with self.assertRaisesRegex(ValueError, "Profile name"):
            self.make_config(profile_name="../unsafe").validate()


if __name__ == "__main__":
    unittest.main()
