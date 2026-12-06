#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON:-python3}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3.12 or newer was not found. Set PYTHON to a compatible executable." >&2
  exit 127
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'; then
  PYTHON_VERSION="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  echo "Python 3.12 or newer is required; found $PYTHON_VERSION." >&2
  exit 1
fi

export PYTHONPATH="$HERE/vendor:$HERE/server${PYTHONPATH:+:$PYTHONPATH}"
exec "$PYTHON_BIN" -s "$HERE/server/server.py"
