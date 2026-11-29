"""Tests for portable release discovery and update staging."""

import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from bridge_manager.updates import (
    ReleaseInfo,
    UpdateError,
    _expected_sha256,
    _validate_archive,
    _version_tuple,
    check_latest_release,
    download_and_stage_update,
)


def make_archive(*, unsafe_path: str | None = None) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in (
            "VSCodeMCPBridge.exe",
            "runtime/python.exe",
            "server/server.py",
            "tunnel-client.exe",
        ):
            archive.writestr(name, b"test")
        if unsafe_path:
            archive.writestr(unsafe_path, b"unexpected")
    return output.getvalue()


class UpdateTests(unittest.TestCase):
    def test_version_parser_accepts_stable_semver(self):
        self.assertEqual(_version_tuple("v1.2.3"), (1, 2, 3))
        self.assertEqual(_version_tuple("0.10.0"), (0, 10, 0))

    def test_version_parser_rejects_non_release_versions(self):
        with self.assertRaises(UpdateError):
            _version_tuple("0.10.0-dev")

    def test_checksum_parser_reads_sha256_file_format(self):
        digest = "a" * 64
        self.assertEqual(
            _expected_sha256(f"{digest}  package.zip\n".encode()), digest
        )

    def test_checksum_parser_rejects_invalid_content(self):
        with self.assertRaises(UpdateError):
            _expected_sha256(b"not a checksum")

    def test_archive_rejects_traversal_paths(self):
        with zipfile.ZipFile(io.BytesIO(make_archive(unsafe_path="../outside.txt"))) as archive:
            with self.assertRaises(UpdateError):
                _validate_archive(archive)

    def test_archive_requires_expected_portable_files(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("VSCodeMCPBridge.exe", b"test")
        with zipfile.ZipFile(io.BytesIO(output.getvalue())) as archive:
            with self.assertRaises(UpdateError):
                _validate_archive(archive)

    @patch("bridge_manager.updates._request_bytes")
    def test_release_check_finds_newer_architecture_asset(self, request_bytes):
        assets = []
        for name in (
            "VSCodeMCPBridge-0.11.0-windows-amd64.zip",
            "VSCodeMCPBridge-0.11.0-windows-amd64.zip.sha256",
        ):
            assets.append(
                {
                    "name": name,
                    "browser_download_url": f"https://example.invalid/{name}",
                    "size": 123,
                }
            )
        payload = {
            "tag_name": "v0.11.0",
            "html_url": "https://github.com/F0xyN0xy/VSCode-MCP-Bridge/releases/tag/v0.11.0",
            "draft": False,
            "prerelease": False,
            "assets": assets,
        }
        request_bytes.return_value = json.dumps(payload).encode()
        release = check_latest_release("0.10.0", "amd64")
        if release is None:
            self.fail("Expected a newer compatible release.")
        self.assertEqual(release.version, "0.11.0")
        self.assertEqual(release.archive_name, "VSCodeMCPBridge-0.11.0-windows-amd64.zip")

    @patch("bridge_manager.updates._request_bytes")
    def test_release_check_returns_none_when_current(self, request_bytes):
        request_bytes.return_value = json.dumps(
            {"tag_name": "v0.10.0", "html_url": "https://example.invalid", "assets": []}
        ).encode()
        self.assertIsNone(check_latest_release("0.10.0", "amd64"))

    @patch("bridge_manager.updates._request_bytes")
    def test_download_verifies_checksum_and_extracts_package(self, request_bytes):
        archive_data = make_archive()
        digest = hashlib.sha256(archive_data).hexdigest()
        release = ReleaseInfo(
            version="0.11.0",
            tag_name="v0.11.0",
            html_url="https://example.invalid/release",
            archive_name="package.zip",
            archive_url="https://example.invalid/package.zip",
            checksum_url="https://example.invalid/package.zip.sha256",
            archive_size=len(archive_data),
        )
        request_bytes.side_effect = [
            f"{digest}  package.zip\n".encode(),
            archive_data,
        ]
        with tempfile.TemporaryDirectory() as temporary:
            install = Path(temporary) / "VSCodeMCPBridge"
            install.mkdir()
            staged = download_and_stage_update(release, install)
            self.assertTrue((staged / "VSCodeMCPBridge.exe").is_file())
            self.assertTrue((staged / "runtime" / "python.exe").is_file())

    @patch("bridge_manager.updates._request_bytes")
    def test_download_rejects_checksum_mismatch(self, request_bytes):
        archive_data = make_archive()
        release = ReleaseInfo(
            version="0.11.0",
            tag_name="v0.11.0",
            html_url="https://example.invalid/release",
            archive_name="package.zip",
            archive_url="https://example.invalid/package.zip",
            checksum_url="https://example.invalid/package.zip.sha256",
            archive_size=len(archive_data),
        )
        request_bytes.side_effect = [("0" * 64 + "  package.zip\n").encode(), archive_data]
        with tempfile.TemporaryDirectory() as temporary:
            install = Path(temporary) / "VSCodeMCPBridge"
            install.mkdir()
            with self.assertRaises(UpdateError):
                download_and_stage_update(release, install)
            self.assertFalse((install.parent / f".{install.name}.update-{os.getpid()}").exists())


if __name__ == "__main__":
    unittest.main()
