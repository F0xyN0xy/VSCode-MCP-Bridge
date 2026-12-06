# Command-line interface

The source checkout provides a command-oriented CLI through the same configuration,
credential, process-status and diagnostics modules used by the Windows desktop manager.
The manager CLI currently depends on Windows Credential Manager and Windows process
identity APIs; it is not part of the Linux server package. Linux installations should
launch the headless MCP server with the packaged `start-linux.sh` script instead; see
[the Linux package guide](LINUX.md).

From the repository root, use the project's Python environment:

```powershell
.\.venv\Scripts\python.exe -m bridge_manager --help
.\.venv\Scripts\python.exe -m bridge_manager version
.\.venv\Scripts\python.exe -m bridge_manager status
.\.venv\Scripts\python.exe -m bridge_manager status --json
.\.venv\Scripts\python.exe -m bridge_manager config show
.\.venv\Scripts\python.exe -m bridge_manager config validate
.\.venv\Scripts\python.exe -m bridge_manager doctor
.\.venv\Scripts\python.exe -m bridge_manager logs --lines 150
.\.venv\Scripts\python.exe -m bridge_manager logs --level WARNING --lines 80
.\.venv\Scripts\python.exe -m bridge_manager logs --since 2026-12-06T16:00:00
.\.venv\Scripts\python.exe -m bridge_manager logs --follow
```

Append `--json` to supported finite commands for machine-readable output. The
configuration command only displays non-secret settings; the Runtime API key
remains in Windows Credential Manager.

## Process status

The desktop manager records only the tunnel-client PID, executable path and
Windows process creation timestamp in its per-user application data directory.
The CLI checks all three values against the live Windows process before reporting
`running`. The creation timestamp and executable check prevent a recycled PID
from being mistaken for the original tunnel-client. No credentials or tunnel
configuration are written to this status record.

The status can be `running`, `stopped`, or `unknown`. Unknown is used when no
manager state has been registered yet or Windows cannot safely verify the
process. A process started by an older manager version may not be discoverable
until the manager is restarted and starts it again.

## Log options

- `--lines N` / `-n N`: number of trailing matching lines.
- `--level DEBUG|INFO|WARNING|ERROR`: minimum severity filter.
- `--since ISO-8601`: show entries at or after a timestamp.
- `--follow` / `-f`: print new entries as the log grows; stop with Ctrl+C.
- `--path FILE`: inspect a different log file.

`--follow` and `--json` cannot be combined. Entries without a recognizable
severity or timestamp are retained by the corresponding filter rather than
silently discarded.

## Lifecycle boundary

The CLI provides inspection, configuration validation, diagnostics and log
viewing. It does not start, stop or restart a tunnel process. The desktop manager
owns that process in its own lifetime; cross-process lifecycle control would
require a separate authenticated local control channel. Use the desktop manager
for Start, Stop and Restart.
