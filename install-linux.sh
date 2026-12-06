#!/usr/bin/env bash
set -euo pipefail

REPOSITORY="F0xyN0xy/VSCode-MCP-Bridge"
INSTALL_DIR="${HOME}/.local/share/vscode-mcp-bridge"
COMMAND_DIR="${HOME}/.local/bin"
COMMAND_PATH="${COMMAND_DIR}/vscode-mcp-bridge"
API_URL="https://api.github.com/repos/${REPOSITORY}/releases/latest"
USER_AGENT="VSCodeMCPBridge-Linux-Setup"

fail() {
  printf 'Error: %s\n' "$*" >&2
  exit 1
}

case "$(uname -m)" in
  x86_64) ARCH="amd64" ;;
  aarch64|arm64) ARCH="arm64" ;;
  *) fail "Unsupported Linux architecture: $(uname -m). Supported: x86_64 and aarch64." ;;
esac

PYTHON_BIN="${PYTHON:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 || fail "Python 3.12+ is required. Install Python and ensure python3 is on PATH."
"$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' ||
  fail "Python 3.12 or newer is required."

command -v curl >/dev/null 2>&1 || fail "curl is required to download the release."
command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is required to verify the download."
command -v tar >/dev/null 2>&1 || fail "tar is required to extract the package."

printf 'VS Code MCP Bridge Linux setup\n'
printf 'Detected architecture: %s\n' "$ARCH"
printf 'Fetching the latest stable GitHub release...\n'

WORK_DIR="$(mktemp -d)"
STAGING_DIR=""
cleanup() {
  rm -rf "$WORK_DIR"
  if [[ -n "$STAGING_DIR" && -d "$STAGING_DIR" ]]; then
    rm -rf "$STAGING_DIR"
  fi
}
trap cleanup EXIT

RELEASE_JSON="$WORK_DIR/release.json"
curl --fail --location --silent --show-error --retry 3 \
  --user-agent "$USER_AGENT" "$API_URL" --output "$RELEASE_JSON"

ARCHIVE_URL=""
CHECKSUM_URL=""
VERSION="$("$PYTHON_BIN" - "$RELEASE_JSON" "$ARCH" "$WORK_DIR" <<'PY'
import json
import re
import sys
from pathlib import Path

release_path, arch, output_dir = sys.argv[1:]
release = json.loads(Path(release_path).read_text(encoding="utf-8"))
if release.get("draft") or release.get("prerelease"):
    raise SystemExit("GitHub did not return a stable release.")

tag = str(release.get("tag_name", ""))
version = tag.removeprefix("v")
if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version):
    raise SystemExit(f"Unsupported release tag: {tag!r}")

archive_name = f"VSCodeMCPBridge-{version}-linux-{arch}.tar.gz"
checksum_name = archive_name + ".sha256"
assets = {item.get("name"): item for item in release.get("assets", [])}
archive = assets.get(archive_name)
checksum = assets.get(checksum_name)
if not archive or not checksum:
    raise SystemExit(
        f"The latest stable release does not yet contain {archive_name} and {checksum_name}. "
        "Wait until the Linux packaging artifacts have been attached to the release."
    )

prefix = "https://github.com/F0xyN0xy/VSCode-MCP-Bridge/releases/download/"
for item in (archive, checksum):
    url = item.get("browser_download_url", "")
    if not url.startswith(prefix):
        raise SystemExit("GitHub returned an unexpected release asset URL.")

Path(output_dir, "archive.url").write_text(archive["browser_download_url"], encoding="utf-8")
Path(output_dir, "checksum.url").write_text(checksum["browser_download_url"], encoding="utf-8")
print(version)
PY
)" || fail "Could not resolve a compatible stable release."

ARCHIVE_NAME="VSCodeMCPBridge-${VERSION}-linux-${ARCH}.tar.gz"
ARCHIVE_PATH="$WORK_DIR/$ARCHIVE_NAME"
CHECKSUM_PATH="$WORK_DIR/$ARCHIVE_NAME.sha256"
ARCHIVE_URL="$(cat "$WORK_DIR/archive.url")"
CHECKSUM_URL="$(cat "$WORK_DIR/checksum.url")"

printf 'Downloading VS Code MCP Bridge %s for Linux %s...\n' "$VERSION" "$ARCH"
curl --fail --location --silent --show-error --retry 3 \
  --user-agent "$USER_AGENT" "$ARCHIVE_URL" --output "$ARCHIVE_PATH"
curl --fail --location --silent --show-error --retry 3 \
  --user-agent "$USER_AGENT" "$CHECKSUM_URL" --output "$CHECKSUM_PATH"

(
  cd "$WORK_DIR"
  sha256sum --check "$ARCHIVE_NAME.sha256"
)

# Validate every archive member before extraction. Only the expected package
# directory is allowed; absolute paths, traversal, and links are rejected.
"$PYTHON_BIN" - "$ARCHIVE_PATH" "$ARCHIVE_NAME" <<'PY'
import sys
import tarfile

archive_path, archive_name = sys.argv[1:]
expected_root = archive_name.removesuffix(".tar.gz")
with tarfile.open(archive_path, "r:gz") as archive:
    for member in archive.getmembers():
        name = member.name
        normalized = name.rstrip("/")
        parts = normalized.split("/")
        if name.startswith("/") or "\\" in name or any(p in ("", ".", "..") for p in parts):
            raise SystemExit(f"Unsafe archive path: {name!r}")
        if parts[0] != expected_root:
            raise SystemExit(f"Unexpected top-level archive path: {name!r}")
        if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
            raise SystemExit(f"Unsupported archive entry: {name!r}")
PY

mkdir -p "$(dirname "$INSTALL_DIR")" "$COMMAND_DIR"
PARENT_DIR="$(cd "$(dirname "$INSTALL_DIR")" && pwd -P)"
INSTALL_DIR="$PARENT_DIR/$(basename "$INSTALL_DIR")"
case "$INSTALL_DIR" in
  "$HOME"/*) ;;
  *) fail "The install directory must be inside your home directory." ;;
esac

if [[ -e "$COMMAND_PATH" ]] && ! grep -q "VSCodeMCPBridge managed launcher" "$COMMAND_PATH" 2>/dev/null; then
  fail "$COMMAND_PATH already exists and is not managed by this installer; it was left unchanged."
fi

STAGING_DIR="$(mktemp -d "$PARENT_DIR/.vscodemcpbridge-stage.XXXXXX")"
BACKUP_DIR="$PARENT_DIR/.vscodemcpbridge-backup.$$"
EXTRACTED_DIR="$STAGING_DIR/$(
  "$PYTHON_BIN" -c 'import sys; print(sys.argv[1].removesuffix(".tar.gz"))' "$ARCHIVE_NAME"
)"

tar -xzf "$ARCHIVE_PATH" -C "$STAGING_DIR"

[[ -f "$EXTRACTED_DIR/start-linux.sh" && -d "$EXTRACTED_DIR/server" && -d "$EXTRACTED_DIR/vendor" ]] ||
  fail "The downloaded package is missing required server files."

if [[ -e "$BACKUP_DIR" ]]; then
  fail "A previous installation backup already exists at $BACKUP_DIR; inspect it before continuing."
fi

HAD_INSTALL=0
if [[ -e "$INSTALL_DIR" ]]; then
  mv "$INSTALL_DIR" "$BACKUP_DIR"
  HAD_INSTALL=1
fi

if ! mv "$EXTRACTED_DIR" "$INSTALL_DIR"; then
  if [[ "$HAD_INSTALL" -eq 1 && -e "$BACKUP_DIR" && ! -e "$INSTALL_DIR" ]]; then
    mv "$BACKUP_DIR" "$INSTALL_DIR"
  fi
  fail "Could not move the new package into place."
fi

LAUNCHER_TMP="$COMMAND_PATH.tmp.$$"
cat > "$LAUNCHER_TMP" <<'LAUNCHER'
#!/usr/bin/env bash
# VSCodeMCPBridge managed launcher
set -euo pipefail
INSTALL_DIR="${HOME}/.local/share/vscode-mcp-bridge"
exec "$INSTALL_DIR/start-linux.sh" "$@"
LAUNCHER
chmod 755 "$LAUNCHER_TMP"
mv -f "$LAUNCHER_TMP" "$COMMAND_PATH"

if [[ "$HAD_INSTALL" -eq 1 ]]; then
  rm -rf "$BACKUP_DIR"
fi
rm -rf "$STAGING_DIR"

printf '\nInstalled VS Code MCP Bridge %s (Linux %s).\n' "$VERSION" "$ARCH"
printf 'Server launcher: %s\n' "$COMMAND_PATH"
printf 'Configure your MCP client to execute that path directly.\n'
printf 'Set MCP_WORKSPACE_ROOT to your existing Documents/Coding directory in the client environment.\n'
if [[ ":$PATH:" != *":$COMMAND_DIR:"* ]]; then
  printf 'Note: %s is not currently on PATH. The absolute launcher path above still works.\n' "$COMMAND_DIR"
fi
printf 'To update, run this setup script again after the new release assets are published.\n'
