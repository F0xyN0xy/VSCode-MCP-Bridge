# VS Code MCP Bridge Roadmap

## Project direction

VS Code MCP Bridge connects an MCP-compatible client to a restricted local development workspace. The MCP server uses local stdio; the Windows manager can start and monitor an external tunnel client for remote access.

The priorities are fast project setup, dependable end-to-end behavior, clear user control, and a security model that accurately describes every trust boundary.

## Implemented in the codebase

These capabilities are present in the current source. Their presence does not mean every client, release package, or remote connection has passed end-to-end acceptance testing.

- Restricted workspace discovery, file listing, bounded UTF-8 reads/writes, search, metadata, and directory-tree inspection.
- Creation of new project directories directly under the configured workspace root using the `create_project` MCP tool.
- Safe nested directory creation inside a selected project.
- Workspace path checks, sensitive-file exclusions, and symbolic-link/junction/reparse-point protections.
- Allowlisted Git read/write tools with branch, remote, hook, filter, and credential-related restrictions.
- Optional VS Code Problems diagnostics through the companion extension.
- Windows setup manager, Credential Manager integration, tunnel lifecycle controls, status cards, logs, and diagnostics.
- Developer build and a separate portable Windows package builder.
- A dashboard restart action that restarts the tunnel-client session to relaunch its managed MCP stdio child.

## Current verification status

The following checks have been reported as completed on the current feature branch. See [docs/TESTING.md](docs/TESTING.md) for the recorded scope and remaining acceptance work.

- Python compilation completed without errors.
- The unit-test suite passed: 33 tests, with one environment-dependent symlink test skipped.
- The isolated stdio E2E test passed on Windows, including launch and clean subprocess shutdown.
- The isolated Git write-tool tests passed, including rejection of unsafe credential, filter, branch, and remote configurations.
- The MCP server integration test passed in an earlier run; rerun it after the final release-candidate edits.
- The PyInstaller manager build completed successfully. The first AMD64 portable ZIP was created, but a subsequent dependency check exposed user-site package leakage; the packaging and launch profiles have been updated to isolate the embedded Python runtime, and a clean rebuild is still required.
- The user reports launching the extracted portable package and connecting to the workspace. The connection was demonstrated with project file listing and Git status. Stop/restart, reconnect, and failure-recovery behavior still need separate acceptance tests.

These results do not establish support for every MCP client, Windows ARM64, or a clean-machine installation.

## Next priorities

### 1. Release quality

- The repository is public, so the updater can read stable release metadata and assets without requiring end users to authenticate with GitHub. Keep update checks user-initiated until the manual update flow has passed end-to-end testing.

- Complete the v0.11.0 release-candidate review and run the complete documented test suite after the final edits.
- Test tunnel stop, restart, disconnect, reconnect, and failure recovery.
- Verify the downloaded GitHub release ZIP against its published SHA-256 checksum.
- Keep release notes, checksums, third-party notices, and tested compatibility claims accurate.

### 2. Workspace workflow

- Keep project creation and nested folder/file creation predictable and fast.
- Consider optional project templates only after the core create/read/write flow is stable.
- Keep project creation limited to one direct child of the configured workspace root; do not add arbitrary filesystem paths or unrestricted shell execution.

### 3. Encryption and remote trust model

- Document which data stays local, which data crosses the tunnel, which components terminate transport encryption, and what each intermediary can access.
- Verify the external tunnel provider's current transport and payload-handling guarantees before making security claims.
- The bridge does not currently implement application-level end-to-end encryption. Do not describe the existing tunnel as E2EE.
- If a first-party remote transport is pursued, design explicit device pairing, authenticated key exchange, forward secrecy, key rotation/revocation, replay protection, and recovery before implementation.
- Prefer established, independently reviewed cryptographic protocols and libraries; do not invent a custom encryption scheme.
- Keep remote access optional and disabled unless the user explicitly enables it.

### 4. Platform and client support

- Keep the MCP server independent of a single AI provider.
- Test named clients and record exact versions and transport methods.
- Investigate Linux and macOS support with appropriate credential storage and packaging.
- Advertise Windows ARM64 or other platform support only after clean installation and runtime tests.

## Non-goals and safety boundaries

- No arbitrary shell or terminal execution as a general-purpose MCP tool.
- No unauthenticated public access to the local MCP server.
- No silent source-file, diagnostic, log, or telemetry uploads.
- No remote access enabled without explicit user choice.
- No weakening of workspace boundaries or user permission settings.
- No claims of E2EE, client compatibility, or platform support without verification.

## Current limitations

- The desktop manager is Windows-focused.
- The MCP server's client-facing local transport is stdio.
- The external tunnel is a separate component and has not been independently security-audited by this project.
- Application-level E2EE is not implemented.
- The VS Code extension exports diagnostics; it is not itself the MCP host.
