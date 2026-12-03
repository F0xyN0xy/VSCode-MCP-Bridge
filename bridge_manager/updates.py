"""Check and safely stage portable Windows manager updates."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import zipfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

REPOSITORY = "F0xyN0xy/VSCode-MCP-Bridge"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_EXTRACTED_BYTES = 1024 * 1024 * 1024
UPDATE_REQUEST_RATE_LIMIT = 10
UPDATE_REQUEST_RATE_WINDOW_SECONDS = 60
ALLOWED_DOWNLOAD_HOSTS = frozenset({
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
})
_UPDATE_REQUEST_TIMES: deque[float] = deque()
_UPDATE_REQUEST_LOCK = threading.Lock()


class UpdateError(RuntimeError):
    """Raised when an update cannot be safely checked, downloaded, or staged."""


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    tag_name: str
    html_url: str
    archive_name: str
    archive_url: str
    checksum_url: str
    archive_size: int


def current_architecture() -> str:
    """Return the release architecture supported by this Windows process."""
    machine = platform.machine().lower()
    if machine in {"amd64", "x86_64"}:
        return "amd64"
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    raise UpdateError(f"Automatic updates are not available for architecture: {machine or 'unknown'}.")


def _version_tuple(value: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value.strip())
    if not match:
        raise UpdateError(f"Unsupported release version format: {value!r}.")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _enforce_request_rate_limit() -> None:
    now = time.monotonic()
    with _UPDATE_REQUEST_LOCK:
        while (
            _UPDATE_REQUEST_TIMES
            and now - _UPDATE_REQUEST_TIMES[0] >= UPDATE_REQUEST_RATE_WINDOW_SECONDS
        ):
            _UPDATE_REQUEST_TIMES.popleft()
        if len(_UPDATE_REQUEST_TIMES) >= UPDATE_REQUEST_RATE_LIMIT:
            wait = max(
                1,
                int(
                    UPDATE_REQUEST_RATE_WINDOW_SECONDS
                    - (now - _UPDATE_REQUEST_TIMES[0])
                ),
            )
            raise UpdateError(
                f"Local update-request rate limit reached. Retry in about {wait} seconds."
            )
        _UPDATE_REQUEST_TIMES.append(now)


def _validate_github_url(url: str) -> None:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise UpdateError("GitHub returned an invalid download URL.") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.fragment
    ):
        raise UpdateError("Update URLs must use HTTPS on an approved GitHub download host.")


def _request_bytes(url: str, *, timeout: int, maximum: int) -> bytes:
    _validate_github_url(url)
    _enforce_request_rate_limit()
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "VSCode-MCP-Bridge-Updater",
            "Accept": "application/vnd.github+json, application/octet-stream, text/plain",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            _validate_github_url(response.geturl())
            length = response.headers.get("Content-Length")
            if length and int(length) > maximum:
                raise UpdateError("The update asset is larger than the allowed download limit.")
            data = response.read(maximum + 1)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"Could not download update metadata or asset: {exc}") from exc
    if len(data) > maximum:
        raise UpdateError("The update asset is larger than the allowed download limit.")
    return data


def check_latest_release(
    installed_version: str,
    architecture: str | None = None,
    *,
    timeout: int = 8,
) -> ReleaseInfo | None:
    """Return a compatible newer stable release, or None when already current."""
    arch = architecture or current_architecture()
    installed = _version_tuple(installed_version)
    payload = _request_bytes(LATEST_RELEASE_API, timeout=timeout, maximum=2 * 1024 * 1024)
    try:
        release = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("GitHub returned invalid release metadata.") from exc

    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    tag_name = release.get("tag_name")
    html_url = release.get("html_url")
    assets = release.get("assets")
    if not isinstance(tag_name, str) or not isinstance(html_url, str) or not isinstance(assets, list):
        raise UpdateError("GitHub release metadata is missing required fields.")
    version = tag_name.removeprefix("v")
    if _version_tuple(version) <= installed:
        return None
    _validate_github_url(html_url)
    if not html_url.startswith(f"https://github.com/{REPOSITORY}/releases/tag/"):
        raise UpdateError("GitHub returned a release page outside the configured repository.")

    expected_name = f"VSCodeMCPBridge-{version}-windows-{arch}.zip"
    asset_by_name: dict[str, dict] = {}
    for asset in assets:
        if isinstance(asset, dict) and isinstance(asset.get("name"), str):
            asset_by_name[asset["name"]] = asset
    archive = asset_by_name.get(expected_name)
    checksum = asset_by_name.get(expected_name + ".sha256")
    if archive is None or checksum is None:
        raise UpdateError(
            f"Release {tag_name} is newer, but its {arch} package or SHA-256 asset is missing."
        )

    archive_url = archive.get("browser_download_url")
    checksum_url = checksum.get("browser_download_url")
    archive_size = archive.get("size")
    if (
        not isinstance(archive_url, str)
        or not isinstance(checksum_url, str)
        or not isinstance(archive_size, int)
        or archive_size < 1
        or archive_size > MAX_ARCHIVE_BYTES
    ):
        raise UpdateError("The release package asset metadata is invalid or too large.")

    return ReleaseInfo(
        version=version,
        tag_name=tag_name,
        html_url=html_url,
        archive_name=expected_name,
        archive_url=archive_url,
        checksum_url=checksum_url,
        archive_size=archive_size,
    )


def _expected_sha256(data: bytes) -> str:
    match = re.search(rb"(?i)\b([0-9a-f]{64})\b", data)
    if not match:
        raise UpdateError("The release SHA-256 file does not contain a valid checksum.")
    return match.group(1).decode("ascii").lower()


def _validate_archive(archive: zipfile.ZipFile) -> None:
    total_size = 0
    required = {
        "VSCodeMCPBridge.exe",
        "runtime/python.exe",
        "server/server.py",
        "server/git_tools.py",
        "server/git_workflow_tools.py",
        "server/vscode_diagnostics.py",
        "tunnel-client.exe",
    }
    found: set[str] = set()
    for item in archive.infolist():
        normalized = item.filename.replace("\\", "/")
        path = PurePosixPath(normalized)
        if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
            raise UpdateError(f"Unsafe path in update archive: {item.filename!r}.")
        if ":" in normalized or re.match(r"^[A-Za-z]:", normalized):
            raise UpdateError(f"Drive-qualified or alternate-stream path in update archive: {item.filename!r}.")
        reserved = {"CON", "PRN", "AUX", "NUL"}
        for part in path.parts:
            stem = part.split(".", 1)[0].upper()
            if stem in reserved or re.fullmatch(r"(?:COM|LPT)[1-9]", stem):
                raise UpdateError(f"Reserved Windows filename in update archive: {item.filename!r}.")
            if part.endswith((".", " ")):
                raise UpdateError(f"Invalid Windows filename in update archive: {item.filename!r}.")
        mode = (item.external_attr >> 16) & 0xFFFF
        if mode and (mode & 0o170000) == 0o120000:
            raise UpdateError(f"Symbolic links are not allowed in update archives: {item.filename!r}.")
        total_size += item.file_size
        if total_size > MAX_EXTRACTED_BYTES:
            raise UpdateError("The extracted update would exceed the allowed size.")
        if not item.is_dir():
            found.add(path.as_posix())
    missing = required - found
    if missing:
        raise UpdateError("The update archive is incomplete: " + ", ".join(sorted(missing)))


def download_and_stage_update(
    release: ReleaseInfo,
    install_directory: Path,
    *,
    timeout: int = 45,
) -> Path:
    """Download, hash-check, inspect, and extract an update beside the install."""
    install = install_directory.resolve()
    if not install.is_dir():
        raise UpdateError("The current manager installation directory does not exist.")
    stage_root: Path | None = None
    try:
        stage_root = Path(
            tempfile.mkdtemp(prefix=f".{install.name}.update-", dir=install.parent)
        )
        ready = stage_root / "ready"
        ready.mkdir()
    except OSError as exc:
        if stage_root is not None:
            shutil.rmtree(stage_root, ignore_errors=True)
        raise UpdateError(f"Could not create an update staging directory: {exc}") from exc
    archive_path = stage_root / release.archive_name
    try:
        checksum_data = _request_bytes(release.checksum_url, timeout=timeout, maximum=4096)
        expected_hash = _expected_sha256(checksum_data)
        archive_data = _request_bytes(
            release.archive_url, timeout=timeout, maximum=MAX_ARCHIVE_BYTES
        )
        if len(archive_data) != release.archive_size:
            raise UpdateError("The downloaded update size does not match GitHub's release metadata.")
        actual_hash = hashlib.sha256(archive_data).hexdigest()
        if actual_hash != expected_hash:
            raise UpdateError("The update SHA-256 check failed; the archive was not installed.")
        archive_path.write_bytes(archive_data)
        try:
            with zipfile.ZipFile(archive_path) as archive:
                _validate_archive(archive)
                archive.extractall(ready)
        except (OSError, zipfile.BadZipFile) as exc:
            raise UpdateError(f"The update ZIP could not be safely extracted: {exc}") from exc
        return ready
    except Exception:
        shutil.rmtree(stage_root, ignore_errors=True)
        raise


def launch_update_helper(
    staged_directory: Path,
    install_directory: Path,
    app_data_directory: Path,
    manager_pid: int,
) -> None:
    """Launch a detached PowerShell helper that swaps folders after this app exits."""
    install = install_directory.resolve()
    staged = staged_directory.resolve()
    if (
        staged.parent.parent != install.parent
        or not staged.parent.name.startswith(f".{install.name}.update-")
        or staged.name != "ready"
        or not staged.is_dir()
    ):
        raise UpdateError("The staged update is not in the expected installation parent.")
    if not (staged / "VSCodeMCPBridge.exe").is_file():
        raise UpdateError("The staged manager executable is missing.")

    backup = install.parent / f".{install.name}.backup-{manager_pid}"
    log_path = app_data_directory / "updates" / "update.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    script = r"""
param(
    [int]$ManagerPid,
    [string]$InstallDirectory,
    [string]$StagedDirectory,
    [string]$BackupDirectory,
    [string]$LogPath
)
$ErrorActionPreference = "Stop"
try {
    Wait-Process -Id $ManagerPid -Timeout 120 -ErrorAction SilentlyContinue
    if (Get-Process -Id $ManagerPid -ErrorAction SilentlyContinue) {
        throw "The manager did not close within 120 seconds; the update was not installed."
    }
    Start-Sleep -Milliseconds 500
    if (Test-Path -LiteralPath $BackupDirectory) {
        throw "A previous update backup already exists. Review it before attempting another update."
    }
    Move-Item -LiteralPath $InstallDirectory -Destination $BackupDirectory
    try {
        Move-Item -LiteralPath $StagedDirectory -Destination $InstallDirectory
        $NewManager = Start-Process -FilePath (Join-Path $InstallDirectory "VSCodeMCPBridge.exe") -WorkingDirectory $InstallDirectory -PassThru
        Start-Sleep -Seconds 8
        $NewManager.Refresh()
        if ($NewManager.HasExited) {
            throw "The updated manager exited during its startup check (exit code $($NewManager.ExitCode))."
        }
    }
    catch {
        if (Test-Path -LiteralPath $InstallDirectory) {
            Remove-Item -LiteralPath $InstallDirectory -Recurse -Force
        }
        if (Test-Path -LiteralPath $BackupDirectory) {
            Move-Item -LiteralPath $BackupDirectory -Destination $InstallDirectory
            $OldManager = Join-Path $InstallDirectory "VSCodeMCPBridge.exe"
            if (Test-Path -LiteralPath $OldManager) {
                Start-Process -FilePath $OldManager -WorkingDirectory $InstallDirectory
            }
        }
        throw
    }
    try {
        Remove-Item -LiteralPath $BackupDirectory -Recurse -Force
        "Update installed successfully." | Set-Content -LiteralPath $LogPath -Encoding UTF8
    }
    catch {
        "Update installed; old-version cleanup failed: $_" | Set-Content -LiteralPath $LogPath -Encoding UTF8
    }
}
catch {
    $_ | Out-String | Set-Content -LiteralPath $LogPath -Encoding UTF8
    exit 1
}
finally {
    $StageRoot = Split-Path -Parent $StagedDirectory
    if (Test-Path -LiteralPath $StageRoot) {
        Remove-Item -LiteralPath $StageRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
}
"""
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".ps1", prefix="vscodemcp-update-", delete=False
    )
    script_path = Path(handle.name)
    try:
        handle.write(script)
        handle.close()
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-ManagerPid",
                str(manager_pid),
                "-InstallDirectory",
                str(install),
                "-StagedDirectory",
                str(staged),
                "-BackupDirectory",
                str(backup),
                "-LogPath",
                str(log_path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=flags,
        )
    except Exception:
        script_path.unlink(missing_ok=True)
        raise
