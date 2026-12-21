# Privacy Policy

Last updated: 6 December 2026

## Scope

This policy describes the VS Code MCP Bridge source project, its Windows desktop manager, its headless Linux MCP server package, and the companion VS Code diagnostics extension. It does not replace the privacy policies of GitHub, OpenAI, the MCP client you choose, or any tunnel/relay provider.

## No project-operated account or analytics service

The project does not operate a hosted account system, telemetry collector, analytics service, or central workspace-content backend. The bridge is designed to run locally for one user. The project maintainers do not receive a copy of your workspace files merely because you install or run the bridge.

The source project does not intentionally send workspace contents to a project-maintained server. Tool results are returned to the MCP client that called the tool; that client may transmit prompts, file contents, tool arguments, results, or diagnostics to its own service according to its own settings and privacy policy.

## Data processed locally

Depending on which features you use, the bridge may read or modify:

- Project and file names, file metadata, and UTF-8 file contents inside the configured Documents/Coding workspace.
- Git status, diffs, commit metadata, and explicitly selected files for staging.
- VS Code Problems diagnostics exported by the companion extension, including diagnostic messages, file paths, ranges, and source labels.
- Non-secret desktop-manager settings stored under the Windows user's AppData VSCodeMCPBridge directory.
- The Runtime API key stored by the desktop manager in Windows Credential Manager.

The activity history is stored locally. On Windows manager runs, the default path is `%APPDATA%\VSCodeMCPBridge\logs\agent-activity.jsonl`; Linux server runs write it only when `MCP_ACTIVITY_LOG` is set. Entries may include timestamps, tool names, selected arguments such as project names, paths, and search queries, outcome, duration, error text, and a short allowlisted result summary. Search queries are truncated, and common secret patterns are redacted on a best-effort basis. File contents, write-file content payloads, and arbitrary tool result payloads are not intentionally recorded. Redaction is not guaranteed to detect every secret, so review logs before sharing them. The log is local and is not uploaded by the bridge itself.

The diagnostics extension writes snapshots to the Windows user's AppData VSCodeMCPBridge/diagnostics directory. These snapshots are local files. Diagnostic messages can include local paths or source snippets. When a connected MCP client requests diagnostics, the returned information is provided to that client and may be processed by its service.

## Network connections and external services

Network activity depends on the features and external components you enable:

- **GitHub:** git_push sends commits and source changes to the configured GitHub origin repository. Pull-request listing, inspection, and creation use the GitHub REST API (api.github.com) and the GitHub CLI authentication already configured on your machine. Creating a pull request sends its title, description, source branch, and target branch to GitHub. The packaged manager's manual update check also requests public release metadata from api.github.com. If you choose to download an update, it downloads the matching Windows release ZIP and its SHA-256 checksum from GitHub's release hosts. These requests do not include workspace contents or credentials; GitHub receives ordinary connection metadata such as your IP address.
- **Remote tunnel:** If you configure the optional tunnel-client, that separate component communicates with its service. The m8ven code analysis reported `platform.openai.com` among the network hosts called by the tunnel-client. The bridge repository does not control or independently audit that provider's infrastructure, payload visibility, retention, or privacy practices. Review the provider's current policy and documentation before enabling remote access.
- **MCP client:** The MCP client receives tool results and may communicate with its own cloud service. Its data handling is outside this project's control.

The bridge does not claim application-level end-to-end encryption. HTTPS transport alone does not establish that an intermediary cannot access payloads. See SECURITY.md.

## Credentials

- The desktop manager stores its Runtime API key in Windows Credential Manager.
- The GitHub pull-request tools obtain an authentication token from the locally installed GitHub CLI (gh auth token). The bridge does not save that token in project files or return it in tool results.
- Do not place credentials in workspace files, commit messages, pull-request descriptions, logs, or issue reports. The bridge blocks common credential-sensitive paths, but no filename-based filter can identify every possible secret.

## Retention and deletion

The bridge does not maintain a project-operated remote database of workspace contents. Local files, Git history, diagnostic snapshots, activity logs, desktop settings, and credentials remain subject to the storage and retention behavior of the operating system, Git, the MCP client, GitHub, and any configured tunnel provider. Activity logs rotate locally when their size limit is reached; users can remove the log files from their configured log directory.

You can remove local diagnostic snapshots from the AppData VSCodeMCPBridge/diagnostics directory, uninstall the companion extension, stop or remove the tunnel configuration, and delete locally stored project files using the relevant Windows or application controls. Removing a local copy does not delete copies already sent to GitHub, an MCP client, or a tunnel provider.

## Children's privacy

The bridge is a developer tool and is not designed to collect personal information from children. It does not require users to create an account with the project.

## Changes and contact

This policy may be updated when the bridge adds or changes network-connected features. For privacy or security questions, contact the repository maintainers through [the GitHub repository](https://github.com/F0xyN0xy/VSCode-MCP-Bridge).
