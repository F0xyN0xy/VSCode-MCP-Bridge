# VS Code MCP Bridge

The companion extension exports read-only VS Code Problems diagnostics for each open workspace folder to:

`%APPDATA%\\VSCodeMCPBridge\\diagnostics\\<project-folder>.json`

The local MCP server reads these snapshots through the `vscode_diagnostics` and `vscode_diagnostic_summary` tools.

## Install

After publication, search the Visual Studio Marketplace in VS Code for **VS Code MCP Bridge** (publisher: `foxynoxy`) and install it.

The extension is a companion to the local VS Code MCP Bridge server; installing it alone does not create an MCP connection. The bridge manager/server must also be configured and running.

## Use

1. Open a project folder in VS Code.
2. The extension exports diagnostics automatically when VS Code reports changes and every 30 seconds.
3. To force an update, open the Command Palette and run **VS Code MCP Bridge: Refresh Diagnostics Snapshot**.
4. Ask your connected MCP client to call `vscode_diagnostics` or `vscode_diagnostic_summary` for the project.

## Test locally

1. Open this repository's `vscode-extension` folder in VS Code.
2. Press `F5` to launch an Extension Development Host.
3. In that new VS Code window, open a project located directly inside your configured `Documents\\Coding` folder.
4. Use the refresh command to force a snapshot update.

## Editor control

The companion extension also provides a local editor-control channel for the MCP server:

- Open and close project files in VS Code tabs.
- Report whether the VS Code window is focused and which workspace file is active.
- Type a file visibly, character by character, while VS Code is focused.
- Stop visible typing if VS Code loses focus or the document is changed by the user.
- Process editor commands through a per-workspace local request/response directory under `%APPDATA%\\VSCodeMCPBridge\\editor`.

The server's `vscode_type_text` tool uses visible typing only when the extension reports a fresh, focused status. Otherwise it writes the file immediately through the existing safe workspace API path. Visible typing is limited to 20,000 characters and 40–100 characters per second. Use `write_file` for larger or explicitly background edits.

To stop visible typing manually, run **VS Code MCP Bridge: Cancel Visible Typing** from the Command Palette.

The extension only accepts commands for workspace folders currently open in that VS Code instance. Paths are constrained to the selected workspace and excluded directories and symbolic links are rejected. The editor IPC channel is local to the current Windows user profile; it is not exposed as a network listener.

## Publish

Publishing is automated from GitHub Actions using Marketplace Trusted Publishing (OIDC), so no long-lived Marketplace token is stored in the repository.

One-time publisher setup:

1. Open the [Visual Studio Marketplace publisher management page](https://marketplace.visualstudio.com/manage/publishers/).
2. Select publisher `foxynoxy` and open **Trusted Publishing**.
3. Create a policy with:
   - Policy name: `VS Code MCP Bridge release workflow`
   - Repository owner: `F0xyN0xy`
   - Repository: `VSCode-MCP-Bridge`
   - Workflow: `publish-vscode-extension.yml`
   - Environment: leave empty
4. Create a GitHub Release after the workflow is on the default branch. The release workflow packages and publishes the version in this folder's `package.json`.

For a private GitHub repository, the first successful OIDC token exchange must happen within 48 hours after creating the Trusted Publishing policy. If the policy is not activated in time, recreate it and run the workflow promptly.

Before the first public release, test the extension in an Extension Development Host and review the package contents. Do not publish a version until the extension has been smoke-tested in VS Code.

## Behavior and privacy

- Diagnostics export is read-only. Editor-control tools can open/close workspace tabs and perform explicitly requested file edits.
- Visible typing is limited to the selected workspace and stops when VS Code loses focus or the user edits the document.
- The extension does not run terminal tasks or arbitrary shell commands.
- Exports file-based diagnostics from open workspace folders only.
- Messages are capped at 2,000 characters and 2,000 diagnostics per workspace.
- Snapshots are written atomically to the current Windows user's AppData directory.
- The MCP server checks that a snapshot belongs to the selected project and marks snapshots older than 15 minutes as stale.
- Diagnostic messages can contain local paths or source snippets. Snapshots remain local in your Windows user profile and are made available through your configured MCP tunnel.
