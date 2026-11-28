# VS Code MCP Bridge

A local Model Context Protocol (MCP) server for inspecting and editing projects inside a restricted Windows `Documents/Coding` workspace.

## Current status

Version: **0.3.0** (initial local integration-tested implementation).

The server exposes workspace listing, file inspection, text and filename search, directory creation, and guarded UTF-8 file writing over MCP STDIO.

## Requirements

- Python 3.12+
- The MCP Python SDK 2.x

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

The integration test creates a temporary test directory inside this repository and removes it after a successful run.

## Workspace scope and safety

- Workspace root: `~/Documents/Coding`
- Only direct child project directories are selectable.
- Generated directories, symbolic links, and common credential-sensitive files are excluded.
- File reads and writes are limited to 1 MB.
- Text search has a 50 MB scan budget.
- Writes to existing files require explicit `overwrite=True`.

This is a local development tool. Do not expose it to an untrusted network without a separate security review and appropriate authentication and authorization.

## Current limitations

- No arbitrary shell or terminal execution.
- No Git operations yet.
- Path checks are application-level safeguards and are not a substitute for OS-level sandboxing.
- The configured workspace path may need adjustment on Windows systems where Documents is redirected to OneDrive.
