# MCP client configuration

The bridge's MCP server uses **stdio**. An MCP client starts the configured Python process and communicates with it over standard input/output. This is the client-neutral integration path; it does not require the OpenAI tunnel client.

## Server entry

A stdio-capable client generally needs a server entry with these fields:

```json
{
  "command": "C:\\path\\to\\python.exe",
  "args": ["C:\\path\\to\\VSCode-MCP-Bridge\\server.py"],
  "env": {
    "MCP_WORKSPACE_ROOT": "C:\\Users\\you\\Documents\\Coding"
  }
}
```

Replace every example path with the actual absolute path on your machine. Use the Python executable from the project's virtual environment when the dependencies are installed there, for example `.venv\\Scripts\\python.exe` on Windows. The workspace value must be the intended workspace root.

The reusable builder in `bridge_manager.client_config` validates these paths and creates the server entry. It intentionally returns only the server entry: each MCP client may use a different outer JSON structure, settings location, or setup UI.

## Client compatibility

This project does not claim that every MCP client has been tested. Compatibility should be recorded only after a real connection test for a specific client version and transport.

| Client | Status | Notes |
| --- | --- | --- |
| ChatGPT | Not verified here | Confirm the supported MCP connection method for the exact ChatGPT product and account before configuring it. |
| Claude Desktop | Not verified here | Use its current documented local MCP server configuration format. |
| Cursor | Not verified here | Use its current documented MCP configuration format. |
| Other MCP clients | Not verified here | Must support launching a local stdio MCP server or provide a compatible adapter. |

## Tool titles and behavior hints

The server publishes a display title and four explicit boolean MCP annotations for every tool: `readOnlyHint`, `destructiveHint`, `idempotentHint`, and `openWorldHint`. Compatible clients can use these hints to label actions or decide when to show confirmation UI. The hints describe expected behavior; they do not grant or deny access, and clients are free to ignore them. For example, `write_file` is marked potentially destructive because `overwrite=True` can replace existing content, while `git_push` is marked open-world because it changes a remote GitHub repository. The server's own path validation and Git restrictions remain in force regardless of client behavior.

## End-of-task verification

The server instructions ask compatible agents to call `verify_project` after editing files and before reporting completion. This is a best-effort instruction: MCP server instructions and tool descriptions cannot force every external client or agent framework to invoke a tool. Clients may ignore the instruction or omit tool calls. The verification tool checks Git status, staged/unstaged whitespace errors, and the latest VS Code Problems snapshot. It does not execute project tests, builds, linters, or arbitrary commands. The agent must report exactly which checks ran and must not claim unexecuted tests passed.

## Security notes

- Use a dedicated Python environment with the bridge's dependencies installed.
- Keep `MCP_WORKSPACE_ROOT` limited to the projects the client should access.
- Do not add API keys or tunnel credentials to this local stdio entry. The local MCP server does not need them.
- Do not expose the stdio process through an unauthenticated network listener.
- Review the client-specific configuration before saving it.

Update the compatibility table only after testing tool discovery, a harmless read operation, expected error handling, and clean client shutdown on the stated client version.

## Transport and encryption

The local server entry uses stdio and does not add application-level encryption to the local process pipe. The desktop manager's optional remote tunnel is a separate transport component. This project has not independently audited that component's infrastructure or payload visibility and does not currently implement application-level end-to-end encryption. Do not infer E2EE from a secure transport connection alone; see [the security policy](../SECURITY.md) before enabling remote access.
