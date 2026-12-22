# VS Code MCP Bridge

[![M8ven Verified](https://m8ven.ai/badge/mcp/f0xyn0xy-vscode-mcp-bridge-v7u429?variant=verified&v=7ec685ab75ab41119610eac2b7624fc1)](https://m8ven.ai/mcp/f0xyn0xy-vscode-mcp-bridge-v7u429?s=readme)
[![M8ven Score](https://m8ven.ai/badge/mcp/f0xyn0xy/vscode-mcp-bridge)](https://m8ven.ai/mcp/f0xyn0xy/vscode-mcp-bridge?s=readme)
[![CI](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![Platforms: Windows and Linux server](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20server-informational)
![MCP SDK 2.x](https://img.shields.io/badge/MCP%20SDK-2.x-6A5ACD)
![Version 0.12.0](https://img.shields.io/badge/version-0.12.0-informational)
![Project status: In development](https://img.shields.io/badge/status-in%20development-orange)
[![Security Policy](https://img.shields.io/badge/security-policy-blue)](SECURITY.md)
[![Privacy Policy](https://img.shields.io/badge/privacy-policy-blue)](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/blob/main/PRIVACY.md)
[![Contributing](https://img.shields.io/badge/contributions-welcome-brightgreen)](CONTRIBUTING.md)

A local Model Context Protocol (MCP) server and Windows desktop manager for inspecting and editing projects inside a restricted `Documents/Coding` workspace. A headless Linux server package is also provided for AMD64 and ARM64; the desktop manager remains Windows-only.

> **Project status:** Active development. The Windows desktop manager targets a single-user local Windows development environment; the Linux distribution is a headless local MCP server. Neither is intended to be exposed directly to untrusted networks.

## Contents

- [Features](#features)
- [MCP client configuration](docs/CLIENTS.md)
- [Command-line interface](docs/CLI.md)
- [Requirements](#requirements)
- [Installation](#installation)
- [Run locally](#run-locally)
- [Build the Windows manager and installer](#build-the-windows-manager-and-installer)
- [Build the Linux server package](docs/LINUX.md)
- [Run integration tests](#run-integration-tests)
- [End-to-end testing guide](docs/TESTING.md)
- [Workspace scope and safety](#workspace-scope-and-safety)
- [Security](#security)
- [Privacy policy](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/blob/main/PRIVACY.md)
- [Contributing](#contributing)
- [Code of conduct](#code-of-conduct)
- [License](#license)
- [Known limitations](#known-limitations)

## Features

### Workspace tools

- List projects and files.
- Create new project folders directly inside the configured workspace root with portable name validation.
- Read UTF-8 files.
- Create directories and write files with overwrite protection.
- Search filenames and file contents.
- Inspect project trees and file metadata.
- Read live VS Code Problems diagnostics (errors, warnings, information and hints) through the companion extension.

### VS Code diagnostics

The companion extension in `vscode-extension/` exports the Problems panel diagnostics for open workspace folders to `%APPDATA%\\VSCodeMCPBridge\\diagnostics`. The MCP tools `vscode_diagnostics` and `vscode_diagnostic_summary` expose the latest snapshot. Snapshots are checked against the selected project path and marked stale after 15 minutes. After its Marketplace release, install **VS Code MCP Bridge Diagnostics** (publisher `foxynoxy`) directly from the VS Code Extensions view. See [the extension guide](vscode-extension/README.md).

### Git tools

- `git_status` — current branch and working-tree status.
- `git_diff` — staged or unstaged diff, optionally scoped to a file.
- `git_log` — recent commit summaries.
- `git_branch` — local branches and current branch.
- `git_show` — commit details and patch, optionally scoped to a file.
- `git_add` — stage explicitly named existing files (up to 50).
- `git_commit` — commit staged changes with a supplied single-line message; local Git hooks are skipped to prevent repository hooks from executing code through the bridge.
- `git_push` — push the current feature branch to the fixed `origin` remote without force-pushing. Direct pushes from `main` and `master` are blocked. Pushes are restricted to credential-free HTTPS URLs hosted on `github.com`; repository-local URL rewrite rules are rejected. Git transport is restricted to HTTPS, and Git Credential Manager is explicitly enabled on Windows; local push hooks are skipped.
- `git_create_branch` — create a local branch from the current commit or a selected commit without switching.
- `git_switch_branch` — switch to an existing local branch only when the working tree is clean; refuses repository-local checkout filters and disables local checkout hooks.
- `git_delete_branch` — delete a merged local branch; the current branch and `main`/`master` are protected.
- `git_list_pull_requests` and `git_get_pull_request` — inspect pull requests for the GitHub `origin`.
- `git_create_pull_request` — create a pull request from an already-pushed branch. It never pushes or merges automatically.
- `verify_project` — check Git status, staged/unstaged whitespace errors, and the latest VS Code Problems snapshot. It deliberately does not execute project tests, builds, linters, or arbitrary repository commands.

Git commits use only the selected repository's local `user.name` and `user.email` settings; the bridge intentionally ignores global Git configuration. If `git_commit` reports a missing author identity, configure it from that repository's terminal with `git config user.name "Your Name"` and `git config user.email "you@example.com"`. You can use your GitHub-provided no-reply address if you prefer not to publish a personal email address. See [GitHub's commit email guidance](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address).

Pull-request tools require the GitHub CLI (`gh`) to be installed and authenticated with `gh auth login`. They use the token supplied by `gh auth token`, require a GitHub HTTPS `origin`, and make bounded requests to the GitHub REST API. The bridge applies a local limit of 20 pull-request API calls per minute and also respects GitHub's rate-limit responses. The portable updater separately limits its GitHub metadata and asset requests to 10 requests per minute.

Git access is implemented as a fixed allowlist of Git operations. There is no arbitrary command or shell execution tool. Branch switching refuses a dirty working tree, branch deletion uses Git's merged-only delete operation, and no branch tool force-deletes or force-pushes.

### Windows desktop manager

- Save non-secret configuration under `%APPDATA%\VSCodeMCPBridge`.
- Store the Runtime API key in Windows Credential Manager.
- Run, stop, and restart the tunnel-client session from the manager; restarting the session causes the tunnel-client to relaunch its managed MCP stdio process.
- Show separate tunnel-process, control-plane, MCP-child, and remote-workspace diagnostic states.
- Display a live, color-highlighted tunnel log tail in the manager; select and copy text with Ctrl+C, use Ctrl+A to select all, or copy the visible log with the Copy log button.
- Open a GitHub bug-report draft when errors are detected; the sanitized report is copied to the clipboard instead of being placed in the URL (avoiding browser URL-length limits). Review it for private information before pasting and submitting; reports are never submitted automatically.
- Minimize the manager to the Windows notification area.
- Optionally launch the manager at sign-in for the current Windows user.

### Agent activity and CLI

The desktop manager records MCP tool calls and manager lifecycle events in a local JSONL activity log at `%APPDATA%\VSCodeMCPBridge\logs\agent-activity.jsonl`. The Activity Log page shows tool names, selected safe arguments, outcomes, durations, and short result summaries. File contents and arbitrary tool payloads are not recorded; common secret patterns are redacted. Raw tunnel-client output remains available as a separate view.

The source-mode manager also provides a CLI for version, status, configuration validation, diagnostics, and log inspection. See [docs/CLI.md](docs/CLI.md). The manager CLI and its process/credential checks are Windows-specific.

### MCP tool metadata

All 27 MCP tools publish a human-readable display title and explicit behavioral hints for read-only access, potentially destructive changes, idempotency, and interaction with external systems. These hints help compatible clients present actions more clearly; they are advisory metadata, not security controls. The server-side workspace and Git restrictions remain authoritative.

## Requirements

- Windows 10/11 on AMD64 or ARM64 for the desktop manager and installer.
- Linux AMD64 (`x86_64`) or ARM64 (`aarch64`) for the headless MCP server package.
- Forgejo packaging requires four native runner labels: `windows-amd64`, `windows-arm64`, `linux-amd64`, and `linux-arm64`.
- Internet access for the Windows installer and updater, and the Linux setup script, to download matching packages from GitHub releases. Forgejo workflow artifacts must be reviewed and manually attached to a GitHub release before the setup installers can download them.
- Git available on `PATH` for the Git tools.
- GitHub CLI (`gh`) installed and authenticated with `gh auth login` (optional; required only for pull-request tools).
- Python 3.12 or newer is required for Linux server packages and source-mode operation; the Windows portable installer includes its own runtime.

The published Windows installer includes the Python runtime, MCP dependencies, desktop manager, MCP server and matching official OpenAI tunnel-client. Pillow and pystray are included in the packaged manager. The Linux archive is a separate headless MCP server package with architecture-specific Python dependencies; it does not include the desktop manager or tunnel-client. See [the Linux package guide](docs/LINUX.md).

## Installation

**Windows:** Download `VSCodeMCPBridge-Setup.exe` from the [latest GitHub release](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/releases/latest). The architecture-neutral Inno Setup bootstrapper detects native Windows AMD64 or ARM64, downloads the matching Bridge ZIP, verifies its SHA-256 checksum, and installs it for the current user without administrator privileges.

**Linux:** Download `VSCodeMCPBridge-Setup-linux.sh` from the [latest GitHub release](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/releases/latest), then run:

```bash
chmod +x VSCodeMCPBridge-Setup-linux.sh
./VSCodeMCPBridge-Setup-linux.sh
```

The script detects AMD64 or ARM64, verifies the matching portable archive against its SHA-256 sidecar, and installs into the current user's home directory. Python 3.12+, curl, tar, and sha256sum are required. The setup script only works after the matching package archives and checksums have been attached to the GitHub release. Forgejo workflow artifacts are not automatically published as release assets; review and attach the artifacts manually.

**Portable packages:** Windows ZIP and Linux TAR.GZ archives can also be extracted and used manually. See [docs/LINUX.md](docs/LINUX.md) for Linux client configuration.

**For source/developer installation**, clone the repository and create a virtual environment:

```powershell
git clone https://github.com/F0xyN0xy/VSCode-MCP-Bridge.git
cd VSCode-MCP-Bridge

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell blocks activation, use the Python executable inside `.venv` directly or follow your organization's approved PowerShell policy. Do not weaken machine-wide execution policy just for this project.

For source mode, download the official OpenAI tunnel-client from the release link shown in the manager, keep it in a stable location, and select it in the setup window.

## MCP client configuration

The MCP server can also be launched directly by MCP clients that support local stdio servers. See [the client configuration guide](docs/CLIENTS.md) for the generic server entry and current compatibility status. Compatibility is not claimed until tested against a specific client version.

## Enable VS Code diagnostics

For local development, open the `vscode-extension` folder in VS Code and press `F5` to test it in an Extension Development Host. For regular use, install **VS Code MCP Bridge Diagnostics** (publisher `foxynoxy`) from the VS Code Extensions view after its Marketplace release. The extension is a companion: the local MCP Bridge server and tunnel still need to be configured separately. See [vscode-extension/README.md](vscode-extension/README.md).

## Run locally

Launch the desktop setup and manager:

```powershell
python -m bridge_manager
```

Alternatively, run the MCP server directly for development:

```powershell
python server.py
```

In the manager, configure the tunnel ID, restricted Runtime API key, workspace, `server.py`, Python executable, and tunnel-client executable. Choose **Save & test** to validate the tunnel configuration, then **Start tunnel** to launch it. Use **Restart MCP server** to restart the tunnel-client session and its managed MCP stdio child, or **Stop tunnel** to stop the session. The API key is stored in Windows Credential Manager and is not written to the JSON configuration or generated YAML profile.

Closing the manager window hides it in the notification area while the manager remains active. Use the tray menu to reopen it or exit. The optional sign-in setting creates a per-user Windows Run registry entry; it does not require administrator privileges.

## Build the Windows manager and installer

The repository provides three separate build paths:

**1. Manager-only developer build**

```powershell
.\build.ps1
```

Output: `dist\VSCodeMCPBridge\VSCodeMCPBridge.exe`. This is a PyInstaller one-folder developer build; it does not include the embedded MCP Python runtime, MCP server files, or OpenAI tunnel-client.

**2. Portable release packages**

```powershell
.\build.ps1
.\package-windows.ps1 -Architecture amd64 -Version 0.12.0
```

The package builder assembles the manager, embedded Python runtime, MCP server files, and official OpenAI tunnel-client archive. It resolves the newest stable upstream release that contains the matching Windows AMD64 full-client ZIP, verifies the ZIP against the release's `SHA256SUMS.txt`, and records the selected version and checksum in `TUNNEL-CLIENT-METADATA.txt`. It creates a versioned ZIP and SHA-256 sidecar in `dist\release`.

**3. Inno Setup installer**

Install [Inno Setup](https://jrsoftware.org/isdl.php) 6.3+ or 7, then run:

```powershell
.\build-installer.ps1 -AppVersion 0.12.0
```

The default local build first runs `package-windows.ps1`, rebuilding the manager and assembling a portable package from the current checkout. It embeds that package and its SHA-256 sidecar into `dist\installer\VSCodeMCPBridge-Setup.exe`. The resulting installer is self-contained and installs the exact source version that was just built; it does not silently fetch an older GitHub release. A local installer targets the architecture of the build machine (AMD64 or ARM64), and the package-building step needs internet access to obtain the embedded Python runtime and official OpenAI tunnel-client.

To compile the architecture-neutral release bootstrapper instead, use `.\build-installer.ps1 -AppVersion 0.12.0 -Bootstrap`. That installer downloads the matching package from the latest stable GitHub release at install time, verifies its checksum, validates archive paths and required files, and installs under the current user's LocalAppData Programs directory. The existing manager configuration remains under `%APPDATA%\VSCodeMCPBridge`, outside the application folder.

The Forgejo Actions **Package Windows** workflow builds both native Windows architectures. It expects `windows-amd64` and `windows-arm64` runners. CI explicitly compiles the architecture-neutral bootstrap installer once on AMD64, because the two architecture jobs run independently. The workflow uploads each portable ZIP separately and uploads the setup installer as a separate artifact. It does not publish a release automatically; attach the reviewed ZIPs, checksums, setup EXE, and setup checksum to a GitHub release.

Neither installer requires administrator privileges. The self-contained local installer needs no internet connection at install time; the `-Bootstrap` variant requires internet access and a published stable release with the matching architecture ZIP and checksum. Close the Bridge manager before reinstalling or upgrading. Review third-party notices and test installers on clean Windows systems of each supported architecture before publishing a release.

## Build the Linux server package

See [docs/LINUX.md](docs/LINUX.md) for portable and setup installation, local builds, MCP client configuration, and limitations. The Forgejo Actions **Package Linux** workflow builds native AMD64 and ARM64 archives on `linux-amd64` and `linux-arm64` runners. It uploads each TAR.GZ archive and checksum, plus one architecture-neutral Linux setup script. It does not publish a release automatically.

## Run integration tests

```powershell
python -m compileall -q server.py git_tools.py git_workflow_tools.py vscode_diagnostics.py bridge_manager tests run_manager.py test_server.py test_git_write_tools.py
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p "test_mcp_e2e.py" -v
python test_server.py
python test_git_write_tools.py
python -m unittest discover -s tests -p "test_git_workflow_tools.py" -v
```

The stdio end-to-end test starts a separate MCP server process against an isolated temporary workspace. It checks tool discovery, project creation, listing, nested directory and file creation, read-back, duplicate and unsafe-name rejection, traversal rejection, and client-context shutdown. It does not exercise the external tunnel or prove remote-client connectivity.

The workspace integration test creates a temporary test directory inside this repository and registers process-exit cleanup so the directory is also removed when the test process exits after a failure. It checks Git tool discovery, workspace operations, safety restrictions, and invalid Git write-tool inputs without intentionally changing repository state.

The separate Git write-tool test creates a disposable project and local bare remote under the configured workspace root, verifies staging and committing, confirms that protected branches and non-GitHub remotes are rejected without changing the remote, and removes the temporary project.

The Git write-tool test uses `MCP_WORKSPACE_ROOT` when set; otherwise it defaults to `~/Documents/Coding`. The CI workflow configures an isolated temporary workspace for its runner.

## Workspace scope and safety

- Default workspace root: `~/Documents/Coding`; the server can start if it is missing, `list_projects` returns an empty list, and an explicit `create_project` call initializes it. An explicitly configured `MCP_WORKSPACE_ROOT` must already exist.
- Only direct child project directories are selectable.
- Generated directories, symbolic links, and common credential-sensitive files are excluded.
- File reads and writes are limited to 1 MB.
- Filename and text searches inspect at most 10,000 files per request; text search also has a 50 MB read budget.
- Search results report when a result or scan limit truncated the search and count inaccessible directories skipped during traversal.
- Writes to existing files require explicit `overwrite=True`.
- Git operations are limited to status, diff, log, branch listing/creation/switching/merged-only deletion, show, explicit file staging, committing staged changes, pushing the current branch to `origin`, and bounded GitHub pull-request operations.
- Pull-request tools require the GitHub CLI to be installed and authenticated. They do not push branches or merge pull requests.
- `verify_project` checks Git status, whitespace errors in staged/unstaged diffs, and available VS Code diagnostics. It does not run project-defined commands or claim that tests/builds passed.
- Staging accepts only explicitly named existing files (maximum 50 per call); bulk staging and credential-sensitive files are blocked.
- Commit operates only on already staged changes, requires a single-line message, and skips local Git hooks.
- Push always targets `origin`, rejects `main` and `master`, requires a credential-free HTTPS GitHub URL, and never uses force. Git credentials must be configured locally.
- Git output is capped and commands have a timeout.
- Expected Git-tool validation and command failures return descriptive MCP tool errors. Raw Git stderr is not returned because it can contain local paths or repository-controlled text.

## Security

Security is a core design concern, but these application-level checks are not a substitute for OS-level isolation. The local MCP stdio process does not add application-level end-to-end encryption. For tunnel transport and trust boundaries, see [SECURITY.md](SECURITY.md); do not assume that use of HTTPS alone means a relay cannot access payloads.

- Read [SECURITY.md](SECURITY.md) for supported versions and responsible vulnerability reporting.
- Do not expose this server or its tunnel endpoint to an untrusted network.
- Keep API keys, tunnel credentials, access tokens, and other secrets out of source control, logs, screenshots, and issue reports.
- Use a dedicated, least-privilege OS account and restrict filesystem permissions where practical.
- Review proposed file changes and Git operations before allowing them to affect important projects.
- The bridge intentionally has no arbitrary shell or command-execution tool.
- The Runtime API key is held by the manager and tunnel-client process; the MCP launcher removes tunnel/API credential variables before starting the MCP server.

## Contributing

Contributions, bug reports, documentation improvements, and security-minded code reviews are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Code of conduct

Please read [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). The project aims to maintain a respectful, constructive environment for everyone.

## License

The main VS Code MCP Bridge project is licensed under the [MIT License](LICENSE). The companion VS Code extension is separately marked MIT-licensed in `vscode-extension/LICENSE` and its Marketplace manifest. Bundled third-party components retain their own licenses and notices; the MIT license does not relicense those components.

## Known limitations

- The workspace path may need adjustment on Windows systems where Documents is redirected to OneDrive.
- Linux support covers the headless MCP server on AMD64 and ARM64 only. The desktop manager, Windows Credential Manager integration, Windows tray controls, updater, and bundled tunnel-client orchestration are not included in Linux archives.
- The PyInstaller developer output is manager-only. The default local Inno Setup build embeds a complete package built from the current checkout and targets the build machine's architecture. The optional `-Bootstrap` installer downloads a matching package from the latest stable GitHub release; that release must contain both architecture-specific ZIPs and their SHA-256 sidecars.
- Packaged Windows builds now expose a manual **Check for updates** action. It checks the latest stable GitHub release for the current architecture, verifies the downloaded ZIP against its SHA-256 sidecar, validates the archive, and stages it beside the installation. After explicit confirmation, a detached helper closes the manager, swaps the installation, starts the new manager, and restores the previous folder if the new process exits during its initial startup check. Source/developer runs cannot self-update. The update flow still needs Windows end-to-end testing against a real published v0.12.0 release; install folders must be writable by the current user.
- Tray support depends on pystray and Pillow and may be unavailable in unusual Windows desktop environments.
- Startup registration is per-user and depends on the manager executable or source checkout remaining at the same path.
- Path checks are application-level safeguards and are not a substitute for OS-level sandboxing. Filesystem race conditions remain possible.
- File reads use bounded binary reads to enforce configured byte limits even if a file grows after its initial metadata check. Search tools report inaccessible directories instead of silently treating every scan as complete.
- Git push restrictions reduce accidental or repository-config-driven redirection, but this remains a local development tool and should not be exposed to untrusted users or networks.
- Git diff path filtering currently requires the selected path to exist in the working tree; deleted-file path filtering is not supported yet.
