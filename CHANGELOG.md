# Changelog

All notable user-facing changes to VS Code MCP Bridge are documented here.

## [0.10.0] - Unreleased

### Added
- Add the `create_project` MCP tool to create a new project directory directly under the configured workspace root.
- Add an isolated stdio end-to-end test that launches the real MCP server process against a temporary workspace.
- Add a dedicated testing and acceptance guide covering automated checks, desktop/tunnel validation, portable packaging, and security review.
- Add a dashboard action to restart the tunnel session and its managed MCP stdio process.
- Add isolated update metadata, checksum, and archive-validation groundwork; automatic update checks remain disabled until a usable release feed is available.

### Added
- Publish explicit boolean MCP behavior annotations and display titles for all 20 tools.
- Add a stdio regression test that verifies all four annotation hints are present and correctly typed on every discovered tool.

### Improved
- Validate project names against Windows filesystem restrictions and reject hidden, reserved, duplicate, and unsafe names.
- Expand workspace and Git integration test coverage and improve MCP content-block and diagnostics timestamp type handling.
- Clarify transport boundaries, encryption limitations, and the absence of application-level end-to-end encryption in the security documentation.
- Update the portable Windows release workflow and package version for the 0.10.0 release.
- Isolate the embedded Python runtime from Windows user-site packages and fail packaging when its dependency check is not clean.
- Provision static ARM64 OpenSSL in the native Windows ARM64 release job so current `cryptography` releases can be built from source without relying on discontinued ARM64 wheels.
- Allow a manual release-workflow run to target an existing release tag and upload both architecture packages there.

### Security
- Document that workspace path checks are not an OS-level sandbox and that the external tunnel component has not been independently audited by this project.
- Explicitly state that HTTPS transport alone does not establish application-level end-to-end encryption.

[0.10.0]: https://github.com/F0xyN0xy/VSCode-MCP-Bridge/compare/v0.9.0...HEAD
