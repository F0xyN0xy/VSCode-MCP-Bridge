"""Safer local Git workflow, GitHub pull-request, and project verification tools."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from activity_log import activity_logged

from vscode_diagnostics import get_vscode_diagnostic_summary


GIT_TIMEOUT_SECONDS = 15
GITHUB_TIMEOUT_SECONDS = 12
GITHUB_API_BASE = "https://api.github.com"
GITHUB_RATE_WINDOW_SECONDS = 60
GITHUB_RATE_LIMIT = 20
_API_CALL_TIMES: deque[float] = deque()
_API_RATE_LOCK = threading.Lock()
SAFE_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,119}$")
PROTECTED_BRANCHES = {"main", "master"}


class GitHubRedirectHandler(HTTPRedirectHandler):
    """Allow GitHub API redirects only when they remain on the same HTTPS host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            target = urlsplit(newurl)
            port = target.port
        except ValueError:
            return None
        if target.scheme != "https" or target.hostname != "api.github.com" or port not in (None, 443):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def register_git_workflow_tools(server, get_project: Callable) -> None:
    """Register local branch workflows, GitHub PR operations, and verification."""

    def resolve_repository(project: str) -> Path:
        try:
            root = get_project(project)
        except (ValueError, FileNotFoundError) as exc:
            raise ToolError(str(exc) or "The selected project does not exist.") from exc

        # Git prints a trailing newline; remove it before treating stdout
        # as a filesystem path (Windows rejects the untrimmed path).
        result = run_git(root, ["rev-parse", "--show-toplevel"]).strip()
        if not result:
            raise ToolError("Git did not return a repository root.")
        if Path(result).resolve(strict=True) != root.resolve(strict=True):
            raise ToolError("Git commands are restricted to the selected project root.")
        return root

    def run_git(
        root: Path,
        args: list[str],
        *,
        timeout: int = GIT_TIMEOUT_SECONDS,
        allow_nonzero: bool = False,
        return_code: list[int] | None = None,
    ) -> str:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", ""),
            "USERPROFILE": os.environ.get("USERPROFILE", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "WINDIR": os.environ.get("WINDIR", ""),
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_PAGER": "cat",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        # Repository-local hooks can run during branch/ref operations. Use
        # a fresh empty directory rather than the Windows NUL device, which
        # Git may interpret as an invalid hooks directory on some versions.
        try:
            with tempfile.TemporaryDirectory(prefix="mcp-git-hooks-") as hooks_dir:
                completed = subprocess.run(
                    [
                        "git",
                        "-c", "core.fsmonitor=false",
                        "-c", f"core.hooksPath={hooks_dir}",
                        *args,
                    ],
                    cwd=root,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    shell=False,
                    check=False,
                )
        except FileNotFoundError as exc:
            raise ToolError("Git executable was not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ToolError(f"Git command timed out after {timeout} seconds.") from exc
        except OSError as exc:
            # Include repr() so Windows path whitespace is visible in diagnostics.
            raise ToolError(
                f"Git could not start (cwd={os.fspath(root)!r}, args={args[:4]!r}): {exc}"
            ) from exc

        if return_code is not None:
            return_code.append(completed.returncode)
        if completed.returncode != 0 and not allow_nonzero:
            raise ToolError("Git could not complete the requested operation. Check the repository state and branch name.")
        return completed.stdout[:100_000]

    def validate_branch_name(name: str) -> str:
        if not isinstance(name, str) or not SAFE_BRANCH.fullmatch(name):
            raise ToolError("Branch name must be 1–120 safe characters and cannot start with punctuation.")
        if name.startswith("-") or name.endswith(("/", ".")) or ".." in name or "//" in name or "@{" in name:
            raise ToolError("The branch name is not a valid Git reference.")
        return name

    def current_branch(root: Path) -> str:
        branch = run_git(root, ["branch", "--show-current"]).strip()
        if not branch:
            raise ToolError("This repository is in a detached-HEAD state; switch to a branch first.")
        return branch

    def github_repository(root: Path) -> tuple[str, str]:
        local_config = run_git(root, ["config", "--local", "--list"])
        if any(
            line.casefold().startswith("url.") and ".insteadof=" in line.casefold()
            for line in local_config.splitlines()
        ):
            raise ToolError("Pull-request operations are blocked while repository-local Git URL rewrite rules are configured.")
        try:
            remote = run_git(root, ["remote", "get-url", "origin"]).strip()
        except ToolError as exc:
            raise ToolError("A GitHub HTTPS origin remote is required for pull-request operations.") from exc
        try:
            parsed = urlsplit(remote)
            port = parsed.port
        except ValueError as exc:
            raise ToolError("The origin remote URL is malformed.") from exc

        if (
            parsed.scheme != "https"
            or parsed.hostname != "github.com"
            or parsed.username is not None
            or parsed.password is not None
            or port not in (None, 443)
            or parsed.query
            or parsed.fragment
        ):
            raise ToolError("Pull-request tools require a credential-free HTTPS GitHub origin URL.")

        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(parts) != 2:
            raise ToolError("The origin URL must identify one GitHub owner/repository.")
        owner = parts[0]
        repository = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repository):
            raise ToolError("The GitHub owner or repository name is invalid.")
        return owner, repository

    def github_token() -> str:
        gh = shutil.which("gh")
        if not gh:
            raise ToolError(
                "GitHub CLI (gh) is required for pull-request tools. Install GitHub CLI and run 'gh auth login'."
            )
        try:
            completed = subprocess.run(
                [gh, "auth", "token", "--hostname", "github.com"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                shell=False,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ToolError("GitHub CLI could not provide an authentication token.") from exc
        token = completed.stdout.strip()
        if completed.returncode != 0 or not token or len(token) > 4096:
            raise ToolError("GitHub CLI is not authenticated. Run 'gh auth login' and retry.")
        return token

    def enforce_api_rate_limit() -> None:
        now = time.monotonic()
        with _API_RATE_LOCK:
            while _API_CALL_TIMES and now - _API_CALL_TIMES[0] >= GITHUB_RATE_WINDOW_SECONDS:
                _API_CALL_TIMES.popleft()
            if len(_API_CALL_TIMES) >= GITHUB_RATE_LIMIT:
                wait = max(1, int(GITHUB_RATE_WINDOW_SECONDS - (now - _API_CALL_TIMES[0])))
                raise ToolError(f"Local GitHub API rate limit reached. Try again in about {wait} seconds.")
            _API_CALL_TIMES.append(now)

    def github_api(root: Path, method: str, endpoint: str, payload: dict | None = None):
        owner, repository = github_repository(root)
        token = github_token()
        enforce_api_rate_limit()
        url = f"{GITHUB_API_BASE}/repos/{quote(owner)}/{quote(repository)}{endpoint}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            url,
            data=data,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "VSCode-MCP-Bridge",
                **({"Content-Type": "application/json"} if data is not None else {}),
            },
        )
        try:
            opener = build_opener(GitHubRedirectHandler())
            with opener.open(request, timeout=GITHUB_TIMEOUT_SECONDS) as response:
                raw = response.read(1_000_001)
                if len(raw) > 1_000_000:
                    raise ToolError("GitHub returned an unexpectedly large response.")
                return json.loads(raw.decode("utf-8"))
        except HTTPError as exc:
            if exc.code == 401:
                raise ToolError("GitHub authentication failed. Run 'gh auth login' again.") from exc
            if exc.code == 403:
                remaining = exc.headers.get("X-RateLimit-Remaining")
                reset = exc.headers.get("X-RateLimit-Reset")
                if remaining == "0" and reset and reset.isdigit():
                    seconds = max(1, int(reset) - int(time.time()))
                    raise ToolError(f"GitHub API rate limit reached. Retry in about {seconds} seconds.") from exc
                raise ToolError("GitHub denied this operation. Check repository permissions and pull-request access.") from exc
            if exc.code == 404:
                raise ToolError("GitHub repository or pull request was not found, or the token cannot access it.") from exc
            if exc.code == 422:
                raise ToolError("GitHub rejected the pull-request data. Check the title, branches, and whether a matching pull request already exists.") from exc
            if exc.code == 429:
                raise ToolError("GitHub is rate limiting requests. Retry later.") from exc
            raise ToolError(f"GitHub API request failed with HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ToolError("GitHub could not be reached. Check the network connection and retry.") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ToolError("GitHub returned an invalid response.") from exc

    def compact_pull_request(item: dict) -> dict:
        return {
            "number": item.get("number"),
            "title": item.get("title"),
            "state": item.get("state"),
            "draft": item.get("draft"),
            "url": item.get("html_url"),
            "head": (item.get("head") or {}).get("ref"),
            "base": (item.get("base") or {}).get("ref"),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
        }

    @server.tool(
        title="Create Git branch",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def git_create_branch(project: str, branch_name: str, start_point: str = "HEAD") -> dict:
        """Create a local branch without switching to it; start_point defaults to the current commit."""
        name = validate_branch_name(branch_name)
        if not isinstance(start_point, str) or not start_point or len(start_point) > 128 or start_point.startswith("-") or ".." in start_point:
            raise ToolError("start_point must be a valid local branch or commit reference.")
        root = resolve_repository(project)
        run_git(root, ["check-ref-format", "--branch", name])
        verified = run_git(root, ["rev-parse", "--verify", f"{start_point}^{{commit}}"]).strip()
        run_git(root, ["branch", "--no-track", name, verified])
        return {"project": project, "branch": name, "created_from": verified[:12], "switched": False}

    @server.tool(
        title="Switch Git branch",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def git_switch_branch(project: str, branch_name: str) -> dict:
        """Switch to an existing local branch; refuses to switch with any staged, modified, or untracked files."""
        name = validate_branch_name(branch_name)
        root = resolve_repository(project)
        current = current_branch(root)
        if current == name:
            return {"project": project, "previous_branch": current, "current_branch": current, "status": "already_on_branch"}
        status = run_git(root, ["status", "--porcelain", "--untracked-files=normal"])
        if status.strip():
            raise ToolError("Cannot switch branches while the working tree has staged, modified, or untracked files. Review or save those changes first.")
        available = run_git(root, ["branch", "--list", "--format=%(refname:short)", name]).splitlines()
        if name not in available:
            raise ToolError("The requested local branch does not exist. Create it or fetch it before switching.")
        local_config = run_git(root, ["config", "--local", "--list"])
        if any(
            line.casefold().startswith("filter.")
            and (".smudge=" in line.casefold() or ".process=" in line.casefold())
            for line in local_config.splitlines()
        ):
            raise ToolError("Branch switching is blocked because repository-local Git checkout filters can execute external commands.")
        run_git(root, ["switch", "--no-guess", name])
        return {"project": project, "previous_branch": current, "current_branch": name, "status": "switched"}

    @server.tool(
        title="Delete merged Git branch",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def git_delete_branch(project: str, branch_name: str) -> dict:
        """Delete a local branch only if it is merged; protected and current branches cannot be deleted."""
        name = validate_branch_name(branch_name)
        if name.casefold() in PROTECTED_BRANCHES:
            raise ToolError("Deleting main or master is blocked.")
        root = resolve_repository(project)
        current = current_branch(root)
        if current == name:
            raise ToolError("Cannot delete the currently checked-out branch. Switch away first.")
        run_git(root, ["branch", "-d", "--", name])
        return {"project": project, "branch": name, "status": "deleted"}

    @server.tool(
        title="List GitHub pull requests",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    @activity_logged
    def git_list_pull_requests(project: str, state: str = "open", max_results: int = 20) -> dict:
        """List GitHub pull requests for origin; state must be open, closed, or all."""
        if state not in {"open", "closed", "all"}:
            raise ToolError("state must be open, closed, or all.")
        if isinstance(max_results, bool) or not isinstance(max_results, int) or not 1 <= max_results <= 30:
            raise ToolError("max_results must be an integer between 1 and 30.")
        root = resolve_repository(project)
        result = github_api(root, "GET", f"/pulls?state={state}&per_page={max_results}&sort=updated&direction=desc")
        if not isinstance(result, list):
            raise ToolError("GitHub returned an unexpected pull-request list.")
        return {"project": project, "repository": "/".join(github_repository(root)), "pull_requests": [compact_pull_request(item) for item in result]}

    @server.tool(
        title="Get GitHub pull request",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    @activity_logged
    def git_get_pull_request(project: str, number: int) -> dict:
        """Get the current state and metadata for one GitHub pull request."""
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 2_000_000_000:
            raise ToolError("number must be a positive integer pull-request number.")
        root = resolve_repository(project)
        result = github_api(root, "GET", f"/pulls/{number}")
        return {"project": project, "repository": "/".join(github_repository(root)), "pull_request": compact_pull_request(result)}

    @server.tool(
        title="Create GitHub pull request",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    @activity_logged
    def git_create_pull_request(
        project: str,
        title: str,
        head: str,
        base: str = "main",
        body: str = "",
        draft: bool = False,
    ) -> dict:
        """Create a GitHub pull request from an already-pushed branch; never pushes or merges automatically."""
        if not isinstance(title, str) or not title.strip() or len(title) > 256:
            raise ToolError("title must contain 1–256 characters.")
        if not isinstance(body, str) or len(body) > 65_000:
            raise ToolError("body must be 65,000 characters or fewer.")
        if not isinstance(draft, bool):
            raise ToolError("draft must be a boolean.")
        head_name = validate_branch_name(head)
        base_name = validate_branch_name(base)
        if head_name == base_name:
            raise ToolError("The pull-request head and base branches must be different.")
        root = resolve_repository(project)
        result = github_api(
            root,
            "POST",
            "/pulls",
            {"title": title.strip(), "head": head_name, "base": base_name, "body": body, "draft": draft},
        )
        return {"project": project, "pull_request": compact_pull_request(result), "status": "created"}

    @server.tool(
        title="Verify project changes",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def verify_project(project: str) -> dict:
        """Call after editing a project: check Git status, staged/unstaged whitespace errors, and current VS Code diagnostics; does not execute project tests."""
        root = resolve_repository(project)
        status_text = run_git(root, ["status", "--short", "--branch", "--untracked-files=normal"])
        unstaged_exit_code: list[int] = []
        staged_exit_code: list[int] = []
        unstaged = run_git(root, ["diff", "--check"], allow_nonzero=True, return_code=unstaged_exit_code)
        staged = run_git(root, ["diff", "--cached", "--check"], allow_nonzero=True, return_code=staged_exit_code)
        diagnostics = get_vscode_diagnostic_summary(get_project, project)

        checks: list[dict[str, object]] = [
            {"name": "git_status", "status": "passed", "details": status_text.strip() or "Working tree clean."},
            {"name": "unstaged_diff_check", "status": "passed" if unstaged_exit_code[0] == 0 else "failed", "details": unstaged.strip() or "No whitespace errors in unstaged changes."},
            {"name": "staged_diff_check", "status": "passed" if staged_exit_code[0] == 0 else "failed", "details": staged.strip() or "No whitespace errors in staged changes."},
        ]
        if diagnostics.get("available"):
            counts = diagnostics.get("counts") or {}
            error_count = int(counts.get("error", 0))
            warning_count = int(counts.get("warning", 0))
            snapshot_stale = diagnostics.get("status") == "stale"
            checks.append({
                "name": "vscode_diagnostics",
                "status": "failed" if error_count and not snapshot_stale else ("warning" if warning_count or snapshot_stale else "passed"),
                "details": {
                    "snapshot_status": diagnostics.get("status"),
                    "errors": error_count,
                    "warnings": warning_count,
                    "information": int(counts.get("information", 0)),
                    "hints": int(counts.get("hint", 0)),
                },
            })
        else:
            checks.append({
                "name": "vscode_diagnostics",
                "status": "not_available",
                "details": diagnostics.get("message", "No diagnostics snapshot is available."),
            })

        failed = any(item["status"] == "failed" for item in checks)
        has_warnings = any(item["status"] == "warning" for item in checks)
        has_skipped = any(item["status"] == "not_available" for item in checks)
        verification_status = (
            "failed" if failed else
            "passed_with_skipped_checks" if has_skipped else
            "passed_with_warnings" if has_warnings else
            "passed"
        )
        return {
            "project": project,
            "passed": not failed,
            "status": verification_status,
            "checks": checks,
            "tests_executed": False,
            "tests_note": "Project-specific tests, builds, and linters were not executed. Run the project's configured test commands separately; this tool does not execute arbitrary repository commands.",
            "recommendation": "Review the reported changes and run the project's own test/build commands before marking the task complete.",
        }
