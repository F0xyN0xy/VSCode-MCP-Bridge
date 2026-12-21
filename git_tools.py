"""Restricted Git inspection and explicitly requested write tools for the VS Code MCP Bridge."""

import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit
from typing import Callable

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from activity_log import activity_logged


MAX_GIT_OUTPUT = 120_000
GIT_TIMEOUT_SECONDS = 15
PROTECTED_BRANCHES = {"main", "master"}
SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")


class GitCommandFailed(Exception):
    """Internal signal for an unsuccessful, allowlisted Git command."""


def register_git_tools(
    server,
    get_project: Callable,
    resolve_inside: Callable,
    is_sensitive_file: Callable[[Path], bool],
) -> None:
    """Register allowlisted Git inspection and explicit write operations."""

    def resolve_project(project: str) -> Path:
        try:
            return get_project(project)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        except FileNotFoundError as exc:
            raise ToolError("The selected project does not exist.") from exc

    def run_git(root: Path, args: list[str]) -> dict:
        # Keep Git's environment deliberately small and disable system/global
        # configuration. Push supplies its required credential helper explicitly.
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
        }

        # Never load global Git configuration. The push operation explicitly
        # supplies the one credential helper it needs on Windows.
        env["GIT_CONFIG_GLOBAL"] = "NUL"

        try:
            completed = subprocess.run(
                # A repository-local fsmonitor command is executable code.
                # Override it for every bridge-issued Git operation.
                ["git", "-c", "core.fsmonitor=false", *args],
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

    @server.tool(
        title="Git status",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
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

    @server.tool(
        title="Git diff",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def git_diff(
        project: str,
        staged: bool = False,
        path: str | None = None,
    ) -> dict:
        """Show unstaged or staged changes; optionally restrict to one existing path."""

        root = repository_root(project)
        relative = validate_path(root, path)

        args = [
            "diff", "--no-ext-diff", "--no-textconv",
            "--no-color", "--unified=3",
        ]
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

    @server.tool(
        title="Git commit history",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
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

    @server.tool(
        title="List Git branches",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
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

    @server.tool(
        title="Show Git commit",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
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
            "--no-textconv",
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


    @server.tool(
        title="Stage Git files",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def git_add(project: str, paths: list[str]) -> dict:
        """Stage explicitly named existing files; directories and bulk staging are not accepted."""

        if not paths or len(paths) > 50:
            raise ToolError("Provide between 1 and 50 explicit file paths.")
        root = repository_root(project)
        validated = []
        for path in paths:
            relative = validate_path(root, path)
            if relative is None:
                raise ToolError("A file path is required; bulk staging is not supported.")
            target = root / relative
            if not target.is_file():
                raise ToolError("Only individual existing files can be staged.")
            if is_sensitive_file(target):
                raise ToolError("Staging credential-sensitive files is blocked.")
            if relative == ".git" or relative.startswith(".git/"):
                raise ToolError("Git metadata cannot be staged.")
            if relative in validated:
                continue

            # Git clean filters can execute arbitrary commands during git add.
            # Refuse files with a configured filter attribute rather than
            # allowing repository-local filter drivers to run.
            attributes = run_git_or_error(
                root,
                ["check-attr", "filter", "--", relative],
                "Git could not inspect attributes for the selected file.",
            )["stdout"]
            if any(
                ": filter: " in line
                and line.rsplit(": filter: ", 1)[1].strip().casefold() not in {"unspecified", "unset"}
                for line in attributes.splitlines()
            ):
                raise ToolError(
                    "Staging files with Git clean filters is blocked because "
                    "filters can execute external commands."
                )

            validated.append(relative)

        result = run_git_or_error(
            root, ["add", "--", *validated],
            "Git could not stage the selected files.",
        )
        return {"project": project, "staged_paths": validated, "status": "staged"}

    @server.tool(
        title="Create Git commit",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    )
    @activity_logged
    def git_commit(project: str, message: str) -> dict:
        """Commit the currently staged changes using the supplied message."""

        if not isinstance(message, str) or not message.strip() or len(message) > 200:
            raise ToolError("Commit message must contain 1 to 200 characters.")
        if "\n" in message or "\r" in message or message.startswith("-"):
            raise ToolError("Commit message must be a single line and cannot start with '-'.")
        root = repository_root(project)
        staged = run_git_or_error(
            root, ["diff", "--cached", "--name-only"],
            "Git could not inspect staged changes.",
        )["stdout"].strip()
        if not staged:
            raise ToolError("There are no staged changes to commit.")

        missing_identity = []
        for setting in ("user.name", "user.email"):
            try:
                identity_value = run_git(root, ["config", "--local", "--get", setting])["stdout"].strip()
            except GitCommandFailed:
                identity_value = ""
            if not identity_value:
                missing_identity.append(setting)

        if missing_identity:
            missing = " and ".join(missing_identity)
            raise ToolError(
                "Git commit author identity is not configured for this repository "
                f"(missing {missing}). Set it locally with "
                '`git config user.name "Your Name"` and '
                '`git config user.email "you@example.com"`, then retry. '
                "The bridge intentionally does not read your global Git identity."
            )

        run_git_or_error(
            root, ["-c", "core.hooksPath=NUL", "-c", "commit.gpgsign=false", "commit", "-m", message],
            "Git could not create the commit. Check repository permissions and staged changes.",
        )
        commit = run_git_or_error(
            root, ["rev-parse", "--short", "HEAD"],
            "Commit was created, but Git could not read its identifier.",
        )["stdout"].strip()
        return {"project": project, "commit": commit, "message": message}

    @server.tool(
        title="Push Git branch",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    @activity_logged
    def git_push(project: str) -> dict:
        """Push the current branch to the fixed origin remote; never force-push."""

        root = repository_root(project)
        branch = run_git_or_error(
            root, ["branch", "--show-current"],
            "Git could not determine the current branch.",
        )["stdout"].strip()
        if not branch:
            raise ToolError("Cannot push from a detached HEAD.")
        if branch.casefold() in PROTECTED_BRANCHES:
            raise ToolError(
                f"Direct pushes to protected branch '{branch}' are blocked. "
                "Create and push a feature branch instead."
            )

        push_url = run_git_or_error(
            root, ["remote", "get-url", "--push", "origin"],
            "The repository has no origin push URL configured.",
        )["stdout"].strip()
        try:
            parsed_url = urlsplit(push_url)
            port = parsed_url.port
        except ValueError as exc:
            raise ToolError("The origin push URL is malformed.") from exc

        path_parts = [part for part in parsed_url.path.split("/") if part]
        if (
            parsed_url.scheme != "https"
            or parsed_url.hostname != "github.com"
            or parsed_url.username is not None
            or parsed_url.password is not None
            or port not in (None, 443)
            or parsed_url.query
            or parsed_url.fragment
            or len(path_parts) != 2
            or any(part in {".", ".."} or "%" in part for part in path_parts)
        ):
            raise ToolError(
                "Push is restricted to credential-free HTTPS GitHub repository URLs."
            )

        # URL rewrite rules can silently redirect an apparently safe remote.
        local_config = run_git(
            root, ["config", "--local", "--list"]
        )["stdout"]
        if any(
            line.casefold().startswith("url.") and ".insteadof=" in line.casefold()
            for line in local_config.splitlines()
        ):
            raise ToolError(
                "Push is blocked because repository-local Git URL rewrite rules are configured."
            )

        try:
            run_git(
                root,
                [
                    # Restrict Git transport to HTTPS and reset any repository-local
                    # credential helper before enabling Git Credential Manager.
                    "-c", "protocol.allow=never",
                    "-c", "protocol.https.allow=always",
                    "-c", "credential.helper=",
                    "-c", "credential.helper=manager",
                    "-c", "core.askPass=",
                    "-c", "core.hooksPath=NUL",
                    "push", "--porcelain", "origin", "HEAD",
                ],
            )
        except GitCommandFailed as exc:
            raise ToolError(
                "Push failed. Check network access, remote permissions, and Git credentials."
            ) from exc
        return {"project": project, "remote": "origin", "branch": branch, "status": "pushed"}
