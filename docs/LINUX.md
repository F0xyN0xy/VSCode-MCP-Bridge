# Linux server package

## Scope

The Linux package is a **headless MCP server distribution** for Linux AMD64 (`x86_64`) and ARM64 (`aarch64`). It contains the MCP server, its Python dependencies, a launcher, and a dependency inventory.

It does not contain the Windows desktop manager, Windows Credential Manager integration, Windows process controls, Windows tray integration, the Windows installer, or the VS Code diagnostics companion's Windows-specific `%APPDATA%` integration. The Windows desktop manager and installer remain Windows-only. This Linux package does not bundle the OpenAI tunnel-client; it is intended for MCP clients that launch a local stdio server directly.

## Requirements

- Linux on `x86_64` (AMD64) or `aarch64` (ARM64).
- Python 3.12 or newer.
- Git on `PATH` for Git tools.
- A writable workspace directory for the projects the MCP server may access.

The release archives vendor the Python dependencies for the target architecture. Build jobs must run on native runners for each architecture; do not build ARM64 wheels on an AMD64 runner and rename the archive.

## Build locally

Run these commands from the repository root on the matching native Linux machine:

```bash
chmod +x package-linux.sh start-linux.sh
python3 -m venv .venv-linux
.venv-linux/bin/python -m pip install --upgrade pip

PYTHON="$PWD/.venv-linux/bin/python" ./package-linux.sh amd64 0.12.0   # native x86_64 only
# or
PYTHON="$PWD/.venv-linux/bin/python" ./package-linux.sh arm64 0.12.0   # native aarch64 only
```

The script verifies the host architecture and Python version, installs dependencies into a private `vendor/` directory, smoke-tests the packaged server import, and creates:

- `dist/release/VSCodeMCPBridge-<version>-linux-amd64.tar.gz`
- `dist/release/VSCodeMCPBridge-<version>-linux-amd64.tar.gz.sha256`

The ARM64 names use `linux-arm64`. The checksum is generated with `sha256sum`.

### Building from Windows with WSL2

On an x86-64 Windows PC, WSL2 with an x86-64 Ubuntu distribution can build the Linux AMD64 archive. Run the build inside the Linux environment rather than invoking the Bash script from PowerShell. On Ubuntu 26.04, for example:

```bash
sudo apt update
sudo apt install -y python3-venv python3-dev git build-essential
```

Then create the environment and build:

```bash
python3 -m venv .venv-linux
.venv-linux/bin/python -m pip install --upgrade pip
PYTHON="$PWD/.venv-linux/bin/python" ./package-linux.sh amd64 0.12.0
```

Use the current working tree through `/mnt/c/...` or copy that working tree into the WSL home filesystem (for example, `~/src/VSCode-MCP-Bridge`). A fresh clone will not contain uncommitted changes from another checkout. WSL2 on an x86-64 laptop is not a native ARM64 environment, so the script will correctly refuse an ARM64 build. Build ARM64 on an actual `aarch64` Linux machine or on a Forgejo runner registered with the `linux-arm64` label.

## Run the package

Extract the archive and make sure the launcher is executable:

```bash
tar -xzf VSCodeMCPBridge-0.12.0-linux-amd64.tar.gz
cd VSCodeMCPBridge-0.12.0-linux-amd64
chmod +x start-linux.sh
mkdir -p "$HOME/Documents/Coding"
MCP_WORKSPACE_ROOT="$HOME/Documents/Coding" ./start-linux.sh
```

The server uses stdio. When an MCP client launches it, configure that client to execute the extracted `start-linux.sh` directly and set `MCP_WORKSPACE_ROOT` to an existing directory. To enable the optional activity history, also set `MCP_ACTIVITY_LOG` to a writable JSONL file path; the server does not create an activity log unless this variable is configured. For example, the command and environment portion of a client configuration is:

```json
{
  "command": "/absolute/path/VSCodeMCPBridge-0.12.0-linux-amd64/start-linux.sh",
  "env": {
    "MCP_WORKSPACE_ROOT": "/home/your-user/Documents/Coding"
  }
}
```

Use the absolute path for `command`. The launcher uses `python3` by default and honors `PYTHON` if Python has a non-standard executable name. It prepends the package's private dependency directory to `PYTHONPATH` and starts Python with user-site packages disabled.

Do not start the stdio server in a separate terminal and expect an MCP client to connect to it; stdio MCP clients normally own the server process and communicate over its standard input/output streams. Do not print banners or diagnostic text to stdout from wrapper scripts because stdout is the MCP protocol channel.

## Forgejo Actions

`.forgejo/workflows/package-linux.yml` builds both Linux architectures with a matrix. It expects two native Forgejo runner labels:

- `linux-amd64` on an `x86_64` Linux host.
- `linux-arm64` on an `aarch64` Linux host.

Each runner must provide Bash, `tar`, `sha256sum`, Git, Python 3.12, and pip. Register/configure these runner labels in Forgejo before dispatching the workflow. The workflow checks the actual machine architecture and fails closed if a label points to the wrong host.

The workflow runs compilation, activity-log tests, filesystem-security tests, and the MCP stdio end-to-end test before packaging. It uploads the two architecture archives and checksum sidecars as Forgejo workflow artifacts. It does **not** create a Forgejo release or publish release assets automatically; review the artifacts and attach them to a release manually when ready.

To start a build, open **Actions → Package Linux → Run workflow** and enter the package version. Pushing a `v*` tag also starts the workflow and derives the package version from the tag.

## Limitations and validation

This package makes the MCP server available on Linux; it does not make the Windows desktop manager cross-platform. Linux process lifecycle management, credential storage, tray UI, automatic updates, and tunnel-client orchestration are separate work and are not included. The package import smoke test does not prove a remote tunnel connection or compatibility with every MCP client. Test the extracted artifact with the actual MCP client before publishing it as a supported Linux release.
