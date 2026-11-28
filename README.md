# VS Code MCP Bridge

A local Model Context Protocol (MCP) server for inspecting and editing projects inside a restricted Windows `Documents/Coding` workspace.

## Current status

The workspace server is version **0.4.0**. This branch adds an allowlist of read-only Git inspection tools and descriptive, sanitized errors for expected Git-tool failures.

### Workspace tools

- List projects and files.
- Read UTF-8 files.
- Create directories and write files with overwrite protection.
- Search filenames and file contents.
- Inspect project trees and file metadata.

### Read-only Git tools

- `git_status` — current branch and working-tree status.
- `git_diff` — staged or unstaged diff, optionally scoped to a file.
- `git_log` — recent commit summaries.
- `git_branch` — local branches and current branch.
- `git_show` — commit details and patch, optionally scoped to a file.

Git access is implemented as a fixed allowlist of Git subcommands. There is no arbitrary command or shell execution tool.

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
```

The integration test creates a temporary test directory inside this repository and removes it after a successful run. It also checks that the five read-only Git tools are registered.

## Workspace scope and safety

- Workspace root: `~/Documents/Coding`
- Only direct child project directories are selectable.
- Generated directories, symbolic links, and common credential-sensitive files are excluded.
- File reads and writes are limited to 1 MB.
- Text search has a 50 MB scan budget.
- Writes to existing files require explicit `overwrite=True`.
- Git commands are limited to status, diff, log, branch listing, and show.
- Git output is capped and commands have a timeout.
- Expected Git-tool validation and command failures return descriptive MCP tool errors. Raw Git stderr is not returned because it can contain local paths or repository-controlled text.

This is a local development tool. Do not expose it to an untrusted network without a separate security review and appropriate authentication and authorization.

## Known limitations and review notes

- The workspace path may need adjustment on Windows systems where Documents is redirected to OneDrive.
- The filename search currently has a result cap but no global scan budget; large workspaces may take a while to search.
- Path checks are application-level safeguards and are not a substitute for OS-level sandboxing. Filesystem race conditions remain possible.
- Git diff path filtering currently requires the selected path to exist in the working tree; deleted-file path filtering is not supported yet.
