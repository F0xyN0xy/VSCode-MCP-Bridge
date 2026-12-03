# Security Policy

## Supported versions

This project is under active development. Security fixes are currently intended for the latest code on the `main` branch. Older commits and feature branches may not receive security updates.

## Reporting a vulnerability

Please do not report exploitable vulnerabilities in a public GitHub issue.

Instead, contact the repository owner privately through GitHub. If GitHub's private vulnerability reporting is enabled for this repository, you can use the repository's **Security → Report a vulnerability** workflow.

When reporting an issue, include:

- A clear description of the affected component and potential impact.
- The commit, branch, or version you tested.
- Reproduction steps that do not access another person's data or damage systems.
- Any relevant logs with credentials, tokens, personal data, and local sensitive paths removed.

Please allow reasonable time for investigation and a fix before publicly disclosing details. Do not test against systems or workspaces you do not own or have explicit permission to assess.

## Security design notes

The bridge is intended for local, single-user development. It is not a hardened multi-user service or a general-purpose remote execution environment.

Current safeguards include workspace path restrictions, symbolic-link/junction/reparse-point checks, Windows path-alias and alternate-data-stream rejection, sensitive-file exclusions, bounded file operations, and a fixed Git command allowlist. Branch switching refuses dirty worktrees, blocks configured checkout filters and local hooks, and branch deletion is merged-only. GitHub pull-request API calls require local GitHub CLI authentication, are restricted to an HTTPS GitHub origin, reject repository-local URL rewrite rules, and are limited to 20 requests per minute per server process. The portable updater separately limits its metadata and asset requests to 10 per minute. Bridge-issued Git operations disable repository-local fsmonitor commands, external diff/text conversion, clean filters on staged files, commit signing, and local hooks; pushing is restricted to HTTPS GitHub remotes.

These safeguards reduce risk but do not provide an OS-level sandbox. Filesystem race conditions and risks from a compromised local account, MCP client, Python environment, tunnel, or host remain relevant.

## MCP tool annotations

Every exposed tool publishes explicit `readOnlyHint`, `destructiveHint`, `idempotentHint`, and `openWorldHint` values. In particular, `write_file` is marked potentially destructive because an explicit overwrite can replace existing file contents, and `git_push` is marked open-world because it updates a remote GitHub repository. These values are behavioral hints for MCP clients, not permissions or enforcement. A client may ignore them; the server's validation, workspace boundary checks, and Git allowlist remain the actual controls.

## Privacy policy

See [PRIVACY.md](https://github.com/F0xyN0xy/VSCode-MCP-Bridge/blob/main/PRIVACY.md) for the data processed locally, optional GitHub API activity, diagnostic snapshots, external MCP clients, and the optional tunnel boundary.

## Transport, encryption, and trust boundaries

- The local MCP server currently communicates with a locally launched MCP client over stdio. This project does not add a separate encryption layer to that local process pipe.
- Remote connectivity is provided by an external tunnel-client component. The bridge repository does not independently audit that provider's infrastructure, payload visibility, retention, or cryptographic implementation.
- Do not interpret HTTPS transport encryption as proof of end-to-end encryption. TLS protects a connection between its endpoints; it does not, by itself, prove that an intermediary or service operating an endpoint cannot access application payloads.
- **Application-level end-to-end encryption is not implemented by this project.** The bridge must not be described as E2EE until a design and implementation have been independently reviewed and tested.
- Before changing remote transport, document the complete data path: MCP client, tunnel client, relay/control plane, local tunnel endpoint, and MCP server. Identify which component can read tool names, arguments, results, file contents, logs, and credentials.
- A future first-party E2EE design must use established cryptographic protocols and reviewed libraries, authenticated device pairing, secure key storage, key rotation and revocation, replay protection, and a documented recovery model. Do not implement custom cryptographic primitives.

## Operational guidance

- Do not expose the server or tunnel endpoint to untrusted networks.
- Keep credentials outside the repository and use least-privilege account permissions.
- Never paste API keys, access tokens, or credential-bearing logs into issues or chats.
- Review proposed file changes and Git operations before allowing them to affect important projects.
- Use the restricted workspace root; do not grant the bridge arbitrary filesystem access.
