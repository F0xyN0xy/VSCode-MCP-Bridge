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

Current safeguards include workspace path restrictions, symbolic-link/junction/reparse-point checks, Windows path-alias and alternate-data-stream rejection, sensitive-file exclusions, bounded file operations, and a fixed Git command allowlist. Bridge-issued Git operations disable repository-local fsmonitor commands, external diff/text conversion, clean filters on staged files, commit signing, and local hooks; pushing is restricted to HTTPS GitHub remotes.

These safeguards reduce risk but do not provide an OS-level sandbox. Filesystem race conditions and risks from a compromised local account, MCP client, Python environment, tunnel, or host remain relevant.

Do not expose the server or tunnel endpoint to untrusted networks. Keep credentials outside the repository and use least-privilege account permissions.
