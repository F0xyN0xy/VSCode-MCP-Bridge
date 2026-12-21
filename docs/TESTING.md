# Testing and acceptance guide

This guide separates automated checks from tests that require a real desktop manager, tunnel, or external MCP client. A passing local test does not prove that the remote tunnel path works.

## 1. Prepare the development environment

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install coverage
```

If the virtual environment is not present, follow the setup steps in the main README first.

## 2. Run automated checks

```powershell
python -m compileall -q server.py git_tools.py git_workflow_tools.py vscode_diagnostics.py bridge_manager tests run_manager.py test_server.py test_git_write_tools.py
python -m coverage run --branch --source=bridge_manager -m unittest discover -s tests -v
python -m coverage report --show-missing
python -m unittest discover -s tests -p "test_mcp_e2e.py" -v
python -m unittest discover -s tests -p "test_git_workflow_tools.py" -v
python -m unittest discover -s tests -p "test_updates.py" -v
python test_server.py
python test_git_write_tools.py
node --check vscode-extension/extension.js
```

The isolated stdio E2E test launches a separate MCP server process with a temporary workspace. It checks MCP startup and tool discovery, project creation and listing, nested directory/file creation and read-back, rejection of duplicate and unsafe project names, path traversal rejection, and client-context shutdown. It does not start the desktop manager, connect the external tunnel, or validate a remote AI client.

The CI coverage report measures the `bridge_manager` package while the setup-manager unit tests run. It is an initial visibility baseline, not a coverage threshold, and it does not measure the separate MCP server subprocesses or prove that every integration path is covered.

The tool-annotation regression test also launches the real server over stdio in an isolated workspace. It verifies the complete 27-tool inventory, a display title for every tool, and explicit boolean values for `readOnlyHint`, `destructiveHint`, `idempotentHint`, and `openWorldHint`. Its expected classifications should be reviewed whenever a tool's behavior changes. These annotations are advisory client metadata, not security enforcement.

The Git workflow integration test uses a disposable repository to check branch creation, dirty-tree switch refusal, switching, merged-only deletion, and project verification. It also verifies that the server starts when the default workspace does not yet exist and creates that directory only after an explicit project-creation request. Pull-request calls are checked for fail-closed behavior when no GitHub origin is configured; live GitHub API behavior requires a separately authenticated account and is not exercised by the offline suite.

The update-module unit tests cover version parsing, release-asset selection, approved GitHub download hosts, checksum parsing and verification, required package contents, and rejection of archive traversal. They do not perform a live GitHub request or execute the PowerShell folder-swap helper. The manager's manual update action is available only in packaged/frozen builds. Before release, test the exact published package by installing the previous release into a writable per-user folder, checking for v0.12.0, verifying the download, installing, and confirming that the updated manager and tunnel start correctly. Also test a controlled startup-failure build in a disposable folder to confirm rollback. Do not run rollback tests against a working installation.

## 3. Editor diagnostics and static checks

The Python tests are also intended to remain clean under Pylance's type analysis. When changing MCP SDK result handling, narrow content-block unions before reading block-specific fields; when reading JSON snapshots, validate values from `Any`/`object` before passing them to typed standard-library APIs. Review the VS Code Problems panel after edits rather than treating passing runtime tests as proof of a clean editor.

## 4. Existing integration tests

`python test_server.py` exercises the server through stdio against the configured workspace and includes filesystem and tool validation checks. It creates temporary test data and registers cleanup.

`python test_git_write_tools.py` uses a disposable repository and local bare remote to exercise Git staging/commit and rejection behavior. Review its output and ensure temporary test directories are removed.

For repeatable CI, set `MCP_WORKSPACE_ROOT` to an isolated temporary directory rather than a personal workspace.

## 5. Manual desktop and tunnel acceptance

Use a disposable project only. Do not test destructive operations against important source repositories.

1. Open the desktop manager and verify the configured workspace root is the intended `Documents\Coding` directory.
2. Run diagnostics and record the process, control-plane, MCP, and workspace results separately.
3. Start the tunnel and confirm the manager reports the expected process and control-plane state.
4. Connect from the intended remote MCP client and discover the bridge tools.
5. Call `list_projects`, then call `create_project` with `{"name": "MCP-Bridge-SmokeTest"}` (use a unique name), create a nested folder, write a harmless text file, and read it back.
6. Try an invalid project name and a path traversal request; confirm both are rejected.
7. Use **Restart MCP server** while the tunnel is running. Confirm the tunnel-client process restarts and the remote MCP client reconnects, or record the manual reconnect step if required.
8. Stop the tunnel and verify the remote client loses access while the local manager reports the stopped state.
9. Start the tunnel again and verify whether the client reconnects automatically or needs a documented manual reconnect.
10. Close the manager using its normal exit action and verify the tunnel process stops. Reopen the manager and check that saved non-secret configuration remains available.
11. Inspect logs and issue-report drafts for secrets, tokens, personal paths, and source contents before sharing anything.

Record the exact manager build, tunnel-client version, MCP client name/version, date, and pass/fail result. Do not mark a client as supported until its complete connection and shutdown path has passed.

## 6. Portable Windows package acceptance

Build the manager and package from the repository root:

```powershell
.\build.ps1
.\package-windows.ps1 -Architecture amd64
```

The package script downloads the pinned embeddable Python runtime and tunnel-client archive. Review the script's version parameters before changing them.

1. Confirm the ZIP and adjacent `.sha256` file exist under `dist\release`.
2. Verify the archive checksum against the generated SHA-256 value.
3. Extract the ZIP to a clean directory outside the source checkout.
4. Confirm the expected manager, embedded runtime, server directory, tunnel binaries, and third-party notices are present.
5. Run `runtime\python.exe -s -m pip check` and confirm it reports no broken requirements. The `-s` flag excludes the Windows user-site directory.
6. Launch the manager from the extracted directory, not from the source checkout.
7. Complete setup using the intended credentials and paths; do not put secrets in screenshots or logs.
8. Repeat the manual desktop and tunnel acceptance steps.
9. Record any missing dependency, setup prompt, architecture issue, or shutdown failure.

Windows AMD64 and ARM64 packaging run as separate native matrix jobs on `windows-amd64` and `windows-arm64` runners. The workflow checks both the Windows host architecture and the Python interpreter architecture before packaging. The architecture-neutral Inno Setup bootstrap installer is compiled once on the AMD64 runner. ARM64 remains subject to a successful native build and clean-device acceptance test.

Linux packaging is separate and covers the headless MCP server only. Follow [docs/LINUX.md](LINUX.md). The Forgejo Linux workflow expects native `linux-amd64` and `linux-arm64` runners, checks `uname -m`, runs Linux-compatible server tests, vendors Python dependencies on the matching architecture, and uploads `.tar.gz` packages with SHA-256 sidecars. The AMD64 job also uploads the architecture-neutral Linux setup script and checksum. It does not build the Windows manager or create a release automatically.

## 7. Encryption and privacy review

Before making encryption claims or implementing a new transport, map every hop between the MCP client and local MCP server; identify which endpoints terminate TLS and which components can read plaintext tool payloads; check the current external tunnel provider's official documentation and version-specific behavior; confirm whether tool arguments/results, diagnostics, logs, and credentials are transmitted or stored by an intermediary; and document key ownership, pairing, revocation, rotation, recovery, replay protection, and forward-secrecy expectations for any proposed E2EE design.

The current bridge does not implement application-level end-to-end encryption. A successful HTTPS connection is not, on its own, evidence of E2EE.

## 8. v0.10.0 release test record (historical)

The following results were reported from the Windows development machine for the current feature branch:

| Check | Result | Scope / note |
| --- | --- | --- |
| `python -m compileall -q server.py git_tools.py bridge_manager tests run_manager.py test_server.py test_git_write_tools.py` | Passed before latest UI changes | No compilation errors were emitted in the reported run. Rerun after current changes. |
| `python -m unittest discover -s tests -v` | Previous run passed; rerun required | 33 tests passed; one symlink test was skipped because symlink creation was unavailable. The restart lifecycle test and updater groundwork tests were added afterward. |
| `python -m unittest discover -s tests -p "test_tunnel_profile.py" -v` | One assertion failed; fix prepared | The test expected unescaped command quotes, while the generated YAML correctly escaped them. The assertion now checks the escaped representation; rerun it. |
| `python -m unittest discover -s tests -p "test_updates.py" -v` | Not run yet | New tests for the updater groundwork; run before considering the module validated. |
| `python test_git_write_tools.py` | Passed | Isolated Git write-tool checks passed, including credential-file, external-filter, protected-branch, and non-GitHub remote rejection. Rejected pushes did not change the local bare remote. |
| `python test_server.py` | Passed | The 20 tools present at the time of this earlier test record were discovered successfully. The inventory has since expanded; rerun this test to validate the current 27-tool inventory. |
| `.\build.ps1` | Passed before latest UI changes | PyInstaller produced the Windows manager executable. Rebuild after current changes. |
| `.\package-windows.ps1 -Architecture amd64` | Passed after isolation fix | Created `VSCodeMCPBridge-0.10.0-windows-amd64.zip`; SHA-256: `d450db8cb446009136be3fbcd1a428b3cc72e248190b6ae2561fde6cf2854be4`. Rebuild after the current restart/UI changes before release. |
| `runtime\python.exe -s -m pip check` | Passed after isolation fix | Reported `No broken requirements found`; `sys.path` no longer included `%APPDATA%\Python\Python312\site-packages`. |
| Extracted portable manager workspace access | User-reported pass | The user reports launching the extracted portable package and connecting to the workspace; project listing and Git status were available. Stop/restart and reconnect behavior have not yet been recorded. |

The portable package's first dependency installation exposed a Python user-site isolation issue: the embeddable interpreter was importing packages from `%APPDATA%\Python\Python312\site-packages`. The package builder and MCP launch profile were updated to use `-s`. The subsequent rebuild reported `No broken requirements found`, and the embedded interpreter's search paths no longer included the user-site directory. Do not uninstall unrelated packages from the user's global Python installation.

Manual update installation is now connected to the packaged manager UI, but it has not yet passed Windows end-to-end acceptance. The unit tests do not execute the detached PowerShell helper or prove rollback on a real Windows installation. Do not claim the updater is fully validated until the published-release and controlled rollback checks above pass.

These results are a historical record from the v0.10.0 release cycle, not validation of the current v0.12.0 development branch. For v0.12.0, rerun the complete command list in section 2, build the Windows AMD64 package through Forgejo Actions, and repeat the extracted-package smoke test against the exact artifacts attached to the GitHub release. Windows ARM64 packaging still requires a native ARM64 Windows runner. Linux AMD64/ARM64 server packages use the separate workflow described above. Do not treat the developer build or a locally generated archive as proof that a published release artifact is correct.

## 9. Dependency security automation

The GitHub Actions workflow runs `pip-audit` against the runtime dependencies declared in `requirements.txt`. The audit job fails when a known vulnerability is reported, so a new finding must be reviewed before merging. The audit checks the resolved dependency set at run time; without a lockfile, transitive versions can change between runs.

Dependabot is configured to check the Python dependencies and GitHub Actions weekly and open update pull requests. Review each update and run the complete test and packaging workflows before merging. Automated version updates are not a substitute for vulnerability triage or compatibility testing.

To run the dependency audit locally:

```powershell
python -m pip install pip-audit
python -m pip_audit --requirement requirements.txt
```

A clean audit means no known vulnerabilities were reported by the tool's current vulnerability data for the resolved dependencies. It does not prove that the application or its dependencies are free of security defects.
