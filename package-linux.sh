#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ARCH="${1:-}"
VERSION="${2:-0.12.0}"

case "$ARCH" in
  amd64)
    EXPECTED_MACHINE="x86_64"
    ;;
  arm64)
    EXPECTED_MACHINE="aarch64"
    ;;
  *)
    echo "Usage: $0 <amd64|arm64> [version]" >&2
    exit 2
    ;;
esac

if [[ "$(uname -m)" != "$EXPECTED_MACHINE" ]]; then
  echo "A native $EXPECTED_MACHINE runner is required; this host reports $(uname -m)." >&2
  exit 1
fi

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$ ]]; then
  echo "Version must be semantic, for example 0.12.0 or 0.12.0-rc.1." >&2
  exit 2
fi

PYTHON_BIN="${PYTHON:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3.12 or newer is required. Set PYTHON to a compatible executable." >&2
  exit 127
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'; then
  PYTHON_VERSION="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  echo "Python 3.12 or newer is required; found $PYTHON_VERSION." >&2
  exit 1
fi

PYTHON_VERSION="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
echo "Building with Python $PYTHON_VERSION"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT
PACKAGE_NAME="VSCodeMCPBridge-${VERSION}-linux-${ARCH}"
STAGE="$WORK_DIR/$PACKAGE_NAME"
SERVER_DIR="$STAGE/server"
mkdir -p "$SERVER_DIR/bridge_manager" "$STAGE/vendor" "$WORK_DIR/workspace"

cp "$ROOT/server.py" "$ROOT/activity_log.py" "$ROOT/tool_errors.py" \
  "$ROOT/git_tools.py" "$ROOT/git_workflow_tools.py" \
  "$ROOT/vscode_diagnostics.py" "$SERVER_DIR/"
cp "$ROOT/bridge_manager/__init__.py" "$SERVER_DIR/bridge_manager/"
cp "$ROOT/start-linux.sh" "$STAGE/start-linux.sh"
cp "$ROOT/install-linux.sh" "$STAGE/install-linux.sh"
cp "$ROOT/README.md" "$STAGE/README.md"
cp "$ROOT/LICENSE" "$STAGE/LICENSE"
cp "$ROOT/docs/LINUX.md" "$STAGE/INSTALL-LINUX.md"
cp "$ROOT/requirements-server.txt" "$STAGE/requirements-server.txt"

printf 'Installing Python dependencies for native %s...\n' "$ARCH"
"$PYTHON_BIN" -m pip install \
  --disable-pip-version-check \
  --no-warn-script-location \
  --no-compile \
  --target "$STAGE/vendor" \
  -r "$ROOT/requirements-server.txt"

"$PYTHON_BIN" -m pip freeze --path "$STAGE/vendor" > "$STAGE/DEPENDENCIES.txt"
chmod +x "$STAGE/start-linux.sh" "$STAGE/install-linux.sh"

printf 'Smoke-testing packaged MCP server imports...\n'
(
  cd "$WORK_DIR"
  PYTHONPATH="$STAGE/vendor:$SERVER_DIR" \
  MCP_WORKSPACE_ROOT="$WORK_DIR/workspace" \
    "$PYTHON_BIN" -s -c 'import server; print("Packaged MCP server import OK")'
)

mkdir -p "$ROOT/dist/release"
ARCHIVE="$ROOT/dist/release/${PACKAGE_NAME}.tar.gz"
rm -f "$ARCHIVE" "$ARCHIVE.sha256"
tar -C "$WORK_DIR" -czf "$ARCHIVE" "$PACKAGE_NAME"
(
  cd "$ROOT/dist/release"
  sha256sum "${PACKAGE_NAME}.tar.gz" > "${PACKAGE_NAME}.tar.gz.sha256"
)

echo "Linux package created: $ARCHIVE"
echo "Checksum: $ARCHIVE.sha256"
