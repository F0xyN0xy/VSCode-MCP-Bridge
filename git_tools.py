"""Read-only Git inspection tools for the VS Code MCP Bridge."""

import os
import re
import subprocess
from pathlib import Path
from typing import Callable

from mcp.server.mcpserver.exceptions import ToolError


MAX_GIT_OUTPUT = 120_000
GIT_TIMEOUT_SECONDS = 15
SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")


class GitCommandFailed(Exception):
    """Internal signal for an unsuccessful, allowlisted Git command."""


def register_git_tools(server, get_project: Callable, resolve_inside: Callable) -> None:
    """Register a small allowlist of read-only Git commands."""

    def resolve_project(project: str) -> Path:
        try:
            return get_project(project)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        except FileNotFoundError as exc:
            raise ToolError("The selected project does not exist.") from exc

    def run_git(root: Path, args: list[str]) -> dict:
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
            "GIT_CONFIG_GLOBAL": "NUL",
        }

        try:
            completed = subprocess.run(
                ["git", *args],
                cwd=root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=GIT_TIMEOUT_SECONDS,
                shell=False,
                check=False,
            )
        except FileNotFoundError as exc:
            raise ToolError("Git executable was not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ToolError(
                f"Git command timed out after {GIT_TIMEOUT_SECONDS} seconds."
            ) from exc

        stdout = completed.stdout
        truncated = len(stdout) > MAX_GIT_OUTPUT

        if truncated:
            stdout = stdout[:MAX_GIT_OUTPUT] + "\n...[output truncated]"

        if completed.returncode != 0:
            # Keep raw stderr out of tool responses: it can contain local paths
            # or repository-controlled text. Callers translate this internal
            # signal into a safe, operation-specific ToolError.
            raise GitCommandFailed()

        return {
            "returncode": completed.returncode,
            "stdout": stdout,
            "truncated": truncated,
        }

    def run_git_or_error(root: Path, args: list[str], message: str) -> dict:
        try:
            return run_git(root, args)
        except GitCommandFailed as exc:
            raise ToolError(message) from exc

    def repository_root(project: str) -> Path:
        root = resolve_project(project)

        try:
            result = run_git(root, ["rev-parse", "--show-toplevel"])
        except GitCommandFailed as exc:
            raise ToolError(
                "The selected project is not a Git repository."
            ) from exc

        git_root = Path(result["stdout"].strip()).resolve(strict=True)

        if git_root != root.resolve(strict=True):
            raise ToolError(
                "Git commands are restricted to the selected project root; "
                "nested or parent repositories are not supported."
            )

        return root

    def validate_path(root: Path, path: str | None) -> str | None:
        if path is None or path == "":
            return None

        try:
            target = resolve_inside(root, path)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        except FileNotFoundError as exc:
            raise ToolError(
                "The Git path must exist inside the selected project."
            ) from exc

        relative = target.relative_to(root)
        return relative.as_posix()

    @server.tool()
    def git_status(project: str) -> dict:
        """Show the current branch and working-tree status (read-only)."""

        root = repository_root(project)
        result = run_git_or_error(
            root,
            ["status", "--short", "--branch", "--untracked-files=normal"],
            "Git could not read the repository status.",
        )
        return {
            "project": project,
            "status": result["stdout"],
            "truncated": result["truncated"],
        }

    @server.tool()
    def git_diff(
        project: str,
        staged: bool = False,
        path: str | None = None,
    ) -> dict:
        """Show unstaged or staged changes; optionally restrict to one existing path."""

        root = repository_root(project)
        relative = validate_path(root, path)

        args = ["diff", "--no-ext-diff", "--no-color", "--unified=3"]
        if staged:
            args.append("--cached")
        args.append("--")
        if relative is not None:
            args.append(relative)

        result = run_git_or_error(
            root,
            args,
            "Git could not produce the requested diff.",
        )
        return {
            "project": project,
            "staged": staged,
            "path": relative,
            "diff": result["stdout"],
            "truncated": result["truncated"],
        }

    @server.tool()
    def git_log(project: str, max_count: int = 10) -> dict:
        """List recent commits without modifying repository state."""

        if not 1 <= max_count <= 30:
            raise ToolError("max_count must be between 1 and 30.")

        root = repository_root(project)
        result = run_git_or_error(
            root,
            [
                "log",
                f"-{max_count}",
                "--date=iso-strict",
                "--pretty=format:%h%x09%ad%x09%an%x09%s",
            ],
            "Git could not read the commit history.",
        )
        return {
            "project": project,
            "commits": result["stdout"],
            "truncated": result["truncated"],
        }

    @server.tool()
    def git_branch(project: str) -> dict:
        """List local branches and identify the current branch."""

        root = repository_root(project)
        current = run_git_or_error(
            root,
            ["branch", "--show-current"],
            "Git could not read the current branch.",
        )
        branches = run_git_or_error(
            root,
            ["branch", "--format=%(refname:short)"],
            "Git could not list local branches.",
        )
        return {
            "project": project,
            "current": current["stdout"].strip(),
            "branches": branches["stdout"].splitlines(),
        }

    @server.tool()
    def git_show(
        project: str,
        commit: str = "HEAD",
        path: str | None = None,
    ) -> dict:
        """Show a commit summary and patch; optionally limit it to one existing path."""

        if not SAFE_REF.fullmatch(commit) or commit.startswith("-") or ".." in commit:
            raise ToolError("Invalid commit reference.")

        root = repository_root(project)
        relative = validate_path(root, path)

        # Resolve the reference to a commit before using it in git show.
        try:
            verified = run_git(
                root,
                ["rev-parse", "--verify", f"{commit}^{{commit}}"],
            )
        except GitCommandFailed as exc:
            raise ToolError(
                "The commit reference does not identify a valid commit."
            ) from exc

        resolved_commit = verified["stdout"].strip()

        args = [
            "show",
            "--no-ext-diff",
            "--no-renames",
            "--no-color",
            "--format=fuller",
            "--stat",
            "--patch",
            resolved_commit,
            "--",
        ]
        if relative is not None:
            args.append(relative)

        result = run_git_or_error(
            root,
            args,
            "Git could not show the requested commit.",
        )
        return {
            "project": project,
            "commit": resolved_commit,
            "path": relative,
            "show": result["stdout"],
            "truncated": result["truncated"],
        }
