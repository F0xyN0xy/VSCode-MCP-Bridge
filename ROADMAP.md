# VS Code MCP Bridge

## What it is

VS Code MCP Bridge connects an AI client to a local development workspace through the Model Context Protocol (MCP).

It provides a controlled set of workspace and Git capabilities, with a Windows desktop manager to configure and monitor the connection. The MCP server currently uses stdio transport, and the manager currently relies on Windows-specific services.

The goal is to make the bridge secure, easy to configure, reliable, and usable with different MCP-compatible AI clients.

## What we want to add

### Better user interface

- A cleaner, more modern manager UI with a clear layout and consistent styling.
- A dashboard showing connection status, selected workspace, active transport, and recent activity.
- A simpler first-time setup and configuration wizard.
- Clear permission controls for workspace access and read/write operations.
- Better logs and diagnostics, including useful error explanations and safe export.
- Accessible keyboard navigation and sensible scaling.

### Support for more AI clients and agents

- Keep the MCP server independent of any single AI provider.
- Add setup instructions and configuration examples for other MCP-compatible clients.
- Test integrations with clients such as ChatGPT, Claude Desktop, Cursor, and other clients where MCP support allows it.
- Document exactly which clients, versions, and transports have been tested.
- Keep client-specific setup separate from the core server.

### More operating systems

- Make the manager and supporting services less dependent on Windows-only APIs.
- Add Linux support, including suitable credential storage and packaging.
- Add macOS support, including Keychain integration and packaging.
- Continue supporting Windows x64 and investigate Windows ARM64.
- Only advertise platforms that have passed installation, upgrade, and runtime testing.

### Our own tunnel / remote connection

- Investigate building a first-party tunnel instead of depending entirely on an external tunnel client.
- Allow a user to securely connect to their local bridge from a remote supported AI client.
- Use explicit device pairing, authentication, short-lived credentials, and the ability to revoke access.
- Keep local connections working without requiring the tunnel.
- Make remote access optional and disabled unless the user enables it.
- Evaluate hosting, privacy, reliability, abuse prevention, and operating costs before deciding whether to run a hosted relay.

### Reliability and release quality

- Improve startup, shutdown, reconnect, and error recovery.
- Make diagnostics useful without exposing secrets or unnecessary workspace content.
- Add stronger automated tests and platform-specific CI checks.
- Verify bundled tools and dependencies, including their versions, integrity, and licenses.
- Provide clear release notes, checksums, and a tested compatibility/support list.

## What we will not add

- Arbitrary shell or terminal execution as a general-purpose MCP tool.
- Unauthenticated public access to a user's local MCP server.
- Silent uploading or collection of source files, logs, diagnostics, or telemetry.
- Remote access that is enabled without the user's explicit choice.
- Claims of support for an AI client, operating system, or architecture that has not been tested.
- A hosted tunnel service before its security, privacy, abuse controls, and operating costs are understood.
- Features that weaken workspace boundaries or bypass the user's permission settings.

## Current limitations to keep in mind

- The desktop manager is currently Windows-focused.
- The MCP server currently uses stdio transport.
- The VS Code extension is for diagnostics; it is not itself the MCP host or the universal AI-client integration.
- Remote tunnel support is currently tied to an external tunnel-client setup.

These are descriptions of the current implementation, not promises about future compatibility.
