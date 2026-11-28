"""Isolated integration tests for Git add, commit, and push tools.

Creates a temporary project and local bare remote inside the configured
workspace root. No GitHub repository or existing project is modified.
"""

import asyncio
import os
import shutil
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

            staged = await client.call_tool(
                "git_add",
                {"project": project_name, "paths": ["sample.txt"]},
            )
            assert not staged.is_error, staged.content
            print("git_add: passed")

            committed = await client.call_tool(
                "git_commit",
                {"project": project_name, "message": "test: verify restricted Git writes"},
            )
            assert not committed.is_error, committed.content
            print("git_commit: passed")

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
        shutil.rmtree(temporary_root, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
