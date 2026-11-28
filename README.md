# VS Code MCP Bridge

A local Model Context Protocol (MCP) server for inspecting and editing projects inside a restricted Windows `Documents/Coding` workspace.

## Current status

The workspace server is version **0.7.0** (security-hardening branch). This version hardens bounded file reads and Git push restrictions.

### Workspace tools

- List projects and files.
- Read UTF-8 files.
- Create directories and write files with overwrite protection.
- Search filenames and file contents.
- Inspect project trees and file metadata.

### Git tools

- `git_status` — current branch and working-tree status.
- `git_diff` — staged or unstaged diff, optionally scoped to a file.
- `git_log` — recent commit summaries.
- `git_branch` — local branches and current branch.
- `git_show` — commit details and patch, optionally scoped to a file.
- `git_add` — stage explicitly named existing files (up to 50).
- `git_commit` — commit staged changes with a supplied single-line message; local Git hooks are skipped to prevent repository hooks from executing code through the bridge.
- `git_push` — push a feature branch to the fixed `origin` remote without force-pushing. Direct pushes from `main` and `master` are blocked. Pushes are restricted to credential-free HTTPS URLs hosted on `github.com`; repository-local URL rewrite rules are rejected. Git transport is restricted to HTTPS, and Git Credential Manager is explicitly enabled on Windows; local push hooks are skipped.

Git access is implemented as a fixed allowlist of Git subcommands. There is no arbitrary command or shell execution tool. Explicit write tools are available for staging named files, committing staged changes, and pushing the current branch to the fixed `origin` remote. They never force-push.

## Requirements

- Python 3.12+
- The MCP Python SDK 2.x
- Git available on `PATH`

Install the dependency in a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "mcp[cli]"
```

## Run locally

```powershell
python server.py
```

The server uses STDIO transport and is intended to be launched by an MCP-compatible client.

## Run integration tests

```powershell
python test_server.py
python test_git_write_tools.py
```

The workspace integration test creates a temporary test directory inside this repository and removes it after a successful run. It also checks Git tool discovery and rejects invalid Git write-tool inputs without changing repository state. The separate Git write-tool test creates a disposable project and local bare remote under Documents/Coding, verifies staging and committing, confirms that protected branches and non-GitHub remotes are rejected without changing the remote, and removes the temporary project.

## Workspace scope and safety

- Workspace root: `~/Documents/Coding`
- Only direct child project directories are selectable.
- Generated directories, symbolic links, and common credential-sensitive files are excluded.
- File reads and writes are limited to 1 MB.
- Filename and text searches inspect at most 10,000 files per request; text search also has a 50 MB read budget.
- Search results report when a result or scan limit truncated the search and count inaccessible directories skipped during traversal.
- Writes to existing files require explicit `overwrite=True`.
- Git commands are limited to status, diff, log, branch listing, show, explicit file staging, committing staged changes, and pushing the current branch to `origin`.
- Staging accepts only explicitly named existing files (maximum 50 per call); bulk staging and credential-sensitive files are blocked.
- Commit operates only on already staged changes, requires a single-line message, and skips local Git hooks.
- Push always targets `origin`, rejects `main` and `master`, requires a credential-free HTTPS GitHub URL, and never uses force. Git credentials must be configured locally.
- Git output is capped and commands have a timeout.
- Expected Git-tool validation and command failures return descriptive MCP tool errors. Raw Git stderr is not returned because it can contain local paths or repository-controlled text.

This is a local development tool. Do not expose it to an untrusted network without a separate security review and appropriate authentication and authorization.

## Known limitations and review notes

- The workspace path may need adjustment on Windows systems where Documents is redirected to OneDrive.
- Path checks are application-level safeguards and are not a substitute for OS-level sandboxing. Filesystem race conditions remain possible.
- File reads use bounded binary reads to enforce the configured byte limits even if a file grows after its initial metadata check. Search tools report inaccessible directories instead of silently treating every scan as complete.
- Git push restrictions reduce accidental or repository-config-driven redirection, but this remains a local development tool and should not be exposed to untrusted users or networks.
- Git diff path filtering currently requires the selected path to exist in the working tree; deleted-file path filtering is not supported yet.
