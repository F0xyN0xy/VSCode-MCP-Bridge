"""Isolated integration tests for Git add, commit, and push tools.

Creates a temporary project and local bare remote inside the configured
workspace root. No GitHub repository or existing project is modified.
"""

import asyncio
from collections.abc import Callable
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters


WORKSPACE_ROOT = Path(
    os.environ.get(
        "MCP_WORKSPACE_ROOT",
        str(Path.home() / "Documents" / "Coding"),
    )
).resolve(strict=True)
PROJECT_DIR = Path(__file__).resolve().parent
SERVER_FILE = PROJECT_DIR / "server.py"


def remove_temporary_tree(path: Path) -> None:
    """Remove a test-owned directory and fail loudly if Windows blocks cleanup."""
    if not path.exists():
        return

    def retry_read_only(
        function: Callable[[str], object],
        target: str,
        error_info: tuple[type[BaseException], BaseException, object],
    ) -> None:
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            function(target)
        except OSError:
            raise error_info[1]

    shutil.rmtree(path, onerror=retry_read_only)
    if path.exists():
        raise OSError(f"Temporary test directory was not removed: {path}")


def run_git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


async def main() -> None:
    temporary_root = Path(
        tempfile.mkdtemp(prefix="mcp-git-write-test-", dir=WORKSPACE_ROOT)
    )
    project_name = temporary_root.name
    remote_dir = temporary_root / "remote.git"

    try:
        # Prepare a throwaway repository with a local bare remote.
        run_git(temporary_root, "init", "--initial-branch=main")
        run_git(temporary_root, "config", "user.name", "MCP Bridge Test")
        run_git(temporary_root, "config", "user.email", "mcp-test@example.invalid")
        subprocess.run(
            ["git", "init", "--bare", str(remote_dir)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        run_git(temporary_root, "remote", "add", "origin", str(remote_dir))

        sample = temporary_root / "sample.txt"
        sample.write_text("Safe isolated Git write-tool test.\n", encoding="utf-8")

        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(SERVER_FILE)],
            cwd=str(PROJECT_DIR),
            env=os.environ.copy(),
        )

        async with Client(parameters) as client:
            print(f"Testing Git write tools in temporary project: {project_name}")

            # Repository-local fsmonitor commands must never execute when the
            # bridge asks Git for status.
            fsmonitor_marker = temporary_root / "fsmonitor-executed.txt"
            run_git(
                temporary_root,
                "config",
                "core.fsmonitor",
                f'cmd /c echo executed > "{fsmonitor_marker}"',
            )
            status = await client.call_tool(
                "git_status",
                {"project": project_name},
            )
            assert not status.is_error, status.content
            assert not fsmonitor_marker.exists(), (
                "git_status executed a repository-local core.fsmonitor command."
            )

            staged = await client.call_tool(
                "git_add",
                {"project": project_name, "paths": ["sample.txt"]},
            )
            assert not staged.is_error, staged.content
            print("git_add: passed")

            # Common credential stores must not be staged even when their
            # filenames are not covered by the old narrow denylist.
            netrc = temporary_root / ".netrc"
            netrc.write_text("machine example.invalid login user password secret\n", encoding="utf-8")
            aws_directory = temporary_root / ".aws"
            aws_directory.mkdir()
            aws_credentials = aws_directory / "credentials"
            aws_credentials.write_text("[default]\naws_access_key_id = example\n", encoding="utf-8")

            for secret_path in (".netrc", ".aws/credentials"):
                blocked_secret = await client.call_tool(
                    "git_add",
                    {"project": project_name, "paths": [secret_path]},
                )
                assert blocked_secret.is_error, (
                    f"git_add accepted credential-sensitive file: {secret_path}"
                )
            print("git_add credential-file rejection: passed")

            # A .gitattributes filter can invoke a configured external clean
            # command during git add. The bridge must reject it before staging.
            filter_marker = temporary_root / "filter-executed.txt"
            (temporary_root / ".gitattributes").write_text(
                "filtered.txt filter=bridge-test\n", encoding="utf-8"
            )
            (temporary_root / "filtered.txt").write_text(
                "must not invoke a clean filter\n", encoding="utf-8"
            )
            run_git(
                temporary_root,
                "config",
                "filter.bridge-test.clean",
                f'cmd /c echo executed > "{filter_marker}"',
            )
            blocked_filter = await client.call_tool(
                "git_add",
                {"project": project_name, "paths": ["filtered.txt"]},
            )
            assert blocked_filter.is_error, (
                "git_add accepted a file with an external Git clean filter."
            )
            assert not filter_marker.exists(), (
                "git_add executed a repository-local clean filter."
            )
            print("git_add external-filter rejection: passed")

            # Missing local author identity should produce actionable guidance,
            # rather than Git's generic "Author identity unknown" failure.
            run_git(temporary_root, "config", "--local", "--unset", "user.name")
            run_git(temporary_root, "config", "--local", "--unset", "user.email")
            missing_author = await client.call_tool(
                "git_commit",
                {"project": project_name, "message": "test: check missing author identity"},
            )
            assert missing_author.is_error
            missing_author_message = str(missing_author.content)
            assert "author identity is not configured" in missing_author_message.lower()
            assert "git config user.name" in missing_author_message
            assert "git config user.email" in missing_author_message

            # Restore the fixture identity before testing a successful commit.
            run_git(temporary_root, "config", "user.name", "MCP Bridge Test")
            run_git(temporary_root, "config", "user.email", "mcp-test@example.invalid")

            # Repository-local signing settings must not launch an external
            # signing program during the bridge's explicit commit operation.
            run_git(temporary_root, "config", "commit.gpgsign", "true")
            run_git(
                temporary_root,
                "config",
                "gpg.program",
                "mcp-bridge-test-missing-gpg-executable",
            )

            committed = await client.call_tool(
                "git_commit",
                {"project": project_name, "message": "test: verify restricted Git writes"},
            )
            assert not committed.is_error, committed.content
            print("git_commit ignored repository-local GPG signing configuration: passed")

            blocked_main = await client.call_tool(
                "git_push",
                {"project": project_name},
            )
            assert blocked_main.is_error, "git_push accepted the protected main branch."
            assert "protected branch" in str(blocked_main.content).lower()
            print("git_push protected-branch rejection: passed")

            run_git(temporary_root, "branch", "-m", "feature/test-push")
            blocked_local_remote = await client.call_tool(
                "git_push",
                {"project": project_name},
            )
            assert blocked_local_remote.is_error, (
                "git_push accepted a local-file remote instead of requiring GitHub HTTPS."
            )
            assert "github" in str(blocked_local_remote.content).lower()
            print("git_push non-GitHub remote rejection: passed")

        remote_refs = run_git(
            temporary_root, "--git-dir", str(remote_dir), "for-each-ref",
            "--format=%(refname)",
        )
        assert not remote_refs, (
            f"Rejected pushes unexpectedly changed the remote: {remote_refs}"
        )
        print("Rejected pushes left the local bare remote untouched.")
        print("All isolated Git write-tool tests passed.")

    finally:
        remove_temporary_tree(temporary_root)


if __name__ == "__main__":
    asyncio.run(main())
