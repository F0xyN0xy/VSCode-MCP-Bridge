# Contributing

Thank you for considering a contribution to VS Code MCP Bridge.

The project is actively evolving. Small, focused changes with clear tests and documentation are easiest to review.

## Before you start

1. Check existing issues and pull requests for related work.
2. For a substantial change, open an issue or discussion first so the intended behaviour can be agreed upon.
3. Never include API keys, tunnel credentials, access tokens, personal data, or private workspace files in a contribution.

## Development setup

Requirements:

- Windows is the primary development and CI platform.
- Python 3.12 or newer.
- Git.
- The dependencies in `requirements.txt`.

Set up the project:

```powershell
git clone https://github.com/F0xyN0xy/VSCode-MCP-Bridge.git
cd VSCode-MCP-Bridge

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Branch and pull request workflow

Use a focused branch from the latest `main`:

```powershell
git switch main
git pull origin main
git switch -c feature/short-description
```

Use `fix/short-description` for bug fixes and `docs/short-description` for documentation-only changes.

Before opening a pull request:

```powershell
python -m compileall -q server.py git_tools.py git_workflow_tools.py vscode_diagnostics.py bridge_manager tests run_manager.py test_server.py test_git_write_tools.py
python -m unittest discover -s tests -v
python test_server.py
python test_git_write_tools.py
python -m unittest discover -s tests -p "test_git_workflow_tools.py" -v
git diff --check
```

Then review your changes:

```powershell
git status
git diff
```

Push your branch and open a pull request targeting `main`. Describe the problem, the solution, relevant security implications, and the tests you ran. Include screenshots only when they help explain a user-facing change, and make sure they contain no secrets or private information.

## Code expectations

- Keep changes focused and avoid unrelated refactors.
- Preserve the workspace boundary and existing safety checks.
- Validate user-supplied paths and Git arguments; do not introduce arbitrary shell execution.
- Avoid logging secrets, credentials, or unnecessary personal filesystem details.
- Add or update tests for behaviour changes, especially rejection paths and boundary conditions.
- Update the README or relevant documentation when behaviour, setup, or limitations change.
- Explain any new dependency and why it is needed.
- Do not weaken security restrictions just to make a test pass.

## Pull request checklist

- [ ] The change has a clear purpose and a focused diff.
- [ ] Tests and compile checks pass locally.
- [ ] Relevant documentation is updated.
- [ ] No secrets, tokens, credentials, or private user data are included.
- [ ] Security and backward-compatibility implications are described.
- [ ] CI passes.

## Scope

By contributing, you agree that your contribution may be reviewed, modified, and included in this project under the repository's applicable licensing terms. A repository license has not been specified in this document; please check the repository for its current license before reusing or redistributing project code.
