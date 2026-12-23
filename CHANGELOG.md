# Changelog

All notable user-facing changes to VS Code MCP Bridge are documented here.

## [0.12.0] - Unreleased

### Added

- Add project-scoped Godot MCP discovery and tool forwarding through the existing bridge, using the Godot server entry in `.vscode/mcp.json`.
- Add a desktop-manager CLI for version, status, configuration validation, diagnostics, and log inspection.
- Add companion-extension editor controls for opening/closing workspace files, reporting VS Code focus, and progressively typing file contents when the editor is active.
- Fall back to atomic API-based file writes when VS Code is unfocused, keeping background editing fast.
- Add a privacy-conscious JSONL activity history for MCP tool calls and manager lifecycle events, with a dedicated Activity Log view.
- Add a headless Linux MCP server package for native AMD64 and ARM64, plus a Forgejo Actions matrix workflow that builds and uploads architecture-specific archives and SHA-256 checksums.

### Fixed

- Return concise MCP errors when a selected project disappears or an invalid project name is supplied, instead of exposing filesystem tracebacks.
- Detect the bundled server, Python runtime, and tunnel-client in installed packages so the manager uses its installed components automatically.
- Preserve saved tunnel configuration during package relocation while continuing to validate the workspace directory and configuration fields.
- Keep the dashboard's control-plane state accurate when dispatcher activity confirms a connection, even after older log entries leave the visible log tail.
- Show actionable guidance when a Git commit is attempted without repository-local author identity.
- Convert expected tool validation and operation failures into concise MCP errors rather than exposing raw tracebacks.

### Improved

- Add regression coverage for stale project selections, packaged-component detection, saved-configuration migration, tunnel readiness diagnostics, and missing Git author identity.
- Use Forgejo Actions on the self-hosted Windows runner for Windows package and installer builds.
- Document the Linux server-only scope separately from the Windows desktop manager and installer.

## [0.11.0] - 2026-12-03

### Added

- Add Git workflow tools for creating local branches, switching branches safely, deleting merged branches, inspecting GitHub pull requests, and creating pull requests from already-pushed branches.
- Add a read-only `verify_project` tool that checks Git status, staged and unstaged whitespace errors, and the latest available VS Code diagnostics.
- Add a manual update action to packaged Windows builds. It discovers releases for the current architecture, verifies downloaded packages with SHA-256 checksums, validates and stages archives, and uses a restart helper with rollback handling.
- Add a privacy policy and bounded GitHub API request rate limiting.

### Improved

- Allow the default workspace directory to be initialized when the user explicitly creates a project, so the server can start even when the directory does not yet exist.
- Keep Git write operations constrained to explicit, allowlisted actions, with safeguards for branch switching, merged-only branch deletion, staging, commits, and pushes.

### Notes

- The manual updater is available in packaged Windows builds; source/developer runs cannot self-update.
- The updater remains user-initiated. Review the release package and its checksum before installation.

## [0.10.0] - Released

### Added

- Add the `create_project` MCP tool to create a new project directory directly under the configured workspace root.
- Add an isolated stdio end-to-end test that launches the real MCP server process against a temporary workspace.
- Add a dedicated testing and acceptance guide covering automated checks, desktop/tunnel validation, portable packaging, and security review.
- Add a dashboard action to restart the tunnel session and its managed MCP stdio process.
- Add updater helpers for GitHub release discovery, SHA-256 verification, and safe archive staging; they are not yet connected to startup or the manager UI.
- Publish explicit boolean MCP behavior annotations and display titles for every registered tool.
- Add a stdio regression test that verifies all four annotation hints are present and correctly typed on every discovered tool.

### Improved

- Validate project names against Windows filesystem restrictions and reject hidden, reserved, duplicate, and unsafe names.
- Expand workspace and Git integration test coverage and improve MCP content-block and diagnostics timestamp type handling.
- Clarify transport boundaries, encryption limitations, and the absence of application-level end-to-end encryption in the security documentation.
- Update the portable Windows release workflow and package version for the 0.10.0 release.
- Isolate the embedded Python runtime from Windows user-site packages and fail packaging when its dependency check is not clean.
- Provision static ARM64 OpenSSL in the native Windows ARM64 release job so current `cryptography` releases can be built from source without relying on discontinued ARM64 wheels.
- Allow a manual release-workflow run to target an existing release tag and upload both architecture packages.

### Security

- Document that workspace path checks are not an OS-level sandbox and that the external tunnel component has not been independently audited by this project.
- Explicitly state that HTTPS transport alone does not establish application-level end-to-end encryption.

[0.12.0]: https://github.com/F0xyN0xy/VSCode-MCP-Bridge/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/F0xyN0xy/VSCode-MCP-Bridge/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/F0xyN0xy/VSCode-MCP-Bridge/compare/v0.9.0...v0.10.0
