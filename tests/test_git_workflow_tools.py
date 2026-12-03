"""Isolated integration tests for local Git workflow and verification tools."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVER_FILE = PROJECT_ROOT / "server.py"


def isolated_git_environment(source: dict[str, str] | None = None) -> dict[str, str]:
    """Remove inherited Git overrides so tests always target their fixture repository."""
    environment = dict(os.environ if source is None else source)
    for key in tuple(environment):
        if key.upper().startswith("GIT_"):
            environment.pop(key, None)
    environment.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_PAGER": "cat",
        }
    )
    return environment


def tool_payload(result) -> dict:
    """Read structured MCP output, falling back to JSON text for older SDK/server responses."""
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        return structured

    for item in result.content or []:
        text = getattr(item, "text", None)
        if not isinstance(text, str):
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload

    raise AssertionError(
        "MCP tool did not return a dictionary payload; "
        f"structured_content={structured!r}, content={result.content!r}"
    )


def run_git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=isolated_git_environment(),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


class GitWorkflowToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_starts_when_default_workspace_is_missing(self):
        with tempfile.TemporaryDirectory(prefix="mcp-bridge-default-home-") as home:
            environment = isolated_git_environment()
            environment.pop("MCP_WORKSPACE_ROOT", None)
            environment.pop("CONTROL_PLANE_API_KEY", None)
            environment["USERPROFILE"] = home
            environment["HOME"] = home
            parameters = StdioServerParameters(
                command=sys.executable,
                args=[str(SERVER_FILE)],
                cwd=str(PROJECT_ROOT),
                env=environment,
            )

            async with Client(server=parameters) as client:
                projects = await client.call_tool("list_projects", {})
                self.assertFalse(projects.is_error, projects.content)
                created = await client.call_tool(
                    "create_project",
                    {"name": "CreatedOnDemand"},
                )
                self.assertFalse(created.is_error, created.content)

            self.assertTrue((Path(home) / "Documents" / "Coding" / "CreatedOnDemand").is_dir())

    async def test_branch_workflow_and_project_verification(self):
        with tempfile.TemporaryDirectory(prefix="mcp-bridge-git-workflow-") as workspace, tempfile.TemporaryDirectory(
            prefix="mcp-bridge-git-appdata-"
        ) as appdata:
            project = Path(workspace) / "SampleProject"
            project.mkdir()
            run_git(project, "init", "--initial-branch=main")
            run_git(project, "config", "user.name", "MCP Bridge Test")
            run_git(project, "config", "user.email", "mcp-test@example.invalid")
            # Use a real empty directory for hooks. On Windows, configuring
            # core.hooksPath to the NUL device can break Git ref transactions.
            empty_hooks = Path(workspace) / "empty-hooks"
            empty_hooks.mkdir()
            run_git(project, "config", "core.hooksPath", str(empty_hooks))
            run_git(project, "config", "commit.gpgsign", "false")
            (project / "README.md").write_text("Temporary test project.\n", encoding="utf-8")
            run_git(project, "add", "README.md")
            run_git(project, "commit", "-m", "test: initialize fixture")
            self.assertEqual(
                run_git(project, "status", "--porcelain", "--untracked-files=all"),
                "",
                "Git fixture must be clean before the MCP server starts.",
            )

            environment = isolated_git_environment()
            environment["MCP_WORKSPACE_ROOT"] = workspace
            environment["APPDATA"] = appdata
            environment.pop("CONTROL_PLANE_API_KEY", None)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=[str(SERVER_FILE)],
                cwd=str(PROJECT_ROOT),
                env=environment,
            )

            async with Client(server=parameters) as client:
                tools = await client.list_tools()
                names = {tool.name for tool in tools.tools}
                expected = {
                    "git_create_branch",
                    "git_switch_branch",
                    "git_delete_branch",
                    "git_list_pull_requests",
                    "git_get_pull_request",
                    "git_create_pull_request",
                    "verify_project",
                }
                self.assertTrue(expected.issubset(names))

                created = await client.call_tool(
                    "git_create_branch",
                    {"project": "SampleProject", "branch_name": "feature/smoke"},
                )
                self.assertFalse(created.is_error, created.content)
                self.assertEqual(
                    run_git(project, "status", "--porcelain", "--untracked-files=all"),
                    "",
                    "Creating a branch must not modify the working tree.",
                )

                invalid = await client.call_tool(
                    "git_create_branch",
                    {"project": "SampleProject", "branch_name": "../outside"},
                )
                self.assertTrue(invalid.is_error)

                # Deletion is allowed for an unmerged branch when it is not
                # checked out; first switch to it to exercise the current-branch
                # safety guard.
                checked_out = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "feature/smoke"},
                )
                self.assertFalse(checked_out.is_error, checked_out.content)
                current_delete = await client.call_tool(
                    "git_delete_branch",
                    {"project": "SampleProject", "branch_name": "feature/smoke"},
                )
                self.assertTrue(current_delete.is_error)
                self.assertIn("currently checked-out", str(current_delete.content).lower())
                switched_back_for_filter_test = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "main"},
                )
                self.assertFalse(switched_back_for_filter_test.is_error, switched_back_for_filter_test.content)

                # A configured repository-local smudge/process filter can run
                # arbitrary commands during checkout, so switching must refuse it.
                run_git(project, "config", "filter.bridge-test.smudge", "cmd /c echo executed")
                blocked_filter_switch = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "feature/smoke"},
                )
                self.assertTrue(blocked_filter_switch.is_error)
                self.assertIn("filters", str(blocked_filter_switch.content).lower())
                run_git(project, "config", "--unset", "filter.bridge-test.smudge")

                switched = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "feature/smoke"},
                )
                self.assertFalse(switched.is_error, switched.content)

                (project / "untracked.txt").write_text("keep me\n", encoding="utf-8")
                blocked_switch = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "main"},
                )
                self.assertTrue(blocked_switch.is_error)
                self.assertIn("working tree", str(blocked_switch.content).lower())
                (project / "untracked.txt").unlink()

                switched_back = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "main"},
                )
                self.assertFalse(switched_back.is_error, switched_back.content)

                protected_delete = await client.call_tool(
                    "git_delete_branch",
                    {"project": "SampleProject", "branch_name": "main"},
                )
                self.assertTrue(protected_delete.is_error)

                deleted = await client.call_tool(
                    "git_delete_branch",
                    {"project": "SampleProject", "branch_name": "feature/smoke"},
                )
                self.assertFalse(deleted.is_error, deleted.content)

                unmerged = await client.call_tool(
                    "git_create_branch",
                    {"project": "SampleProject", "branch_name": "feature/unmerged"},
                )
                self.assertFalse(unmerged.is_error, unmerged.content)
                switched_unmerged = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "feature/unmerged"},
                )
                self.assertFalse(switched_unmerged.is_error, switched_unmerged.content)
                (project / "unmerged.txt").write_text("not merged\n", encoding="utf-8")
                run_git(project, "add", "unmerged.txt")
                run_git(project, "commit", "-m", "test: create unmerged branch")
                switched_main = await client.call_tool(
                    "git_switch_branch",
                    {"project": "SampleProject", "branch_name": "main"},
                )
                self.assertFalse(switched_main.is_error, switched_main.content)
                refuse_unmerged_delete = await client.call_tool(
                    "git_delete_branch",
                    {"project": "SampleProject", "branch_name": "feature/unmerged"},
                )
                self.assertTrue(refuse_unmerged_delete.is_error)

                verification = await client.call_tool(
                    "verify_project",
                    {"project": "SampleProject"},
                )
                self.assertFalse(verification.is_error, verification.content)
                verification_payload = tool_payload(verification)
                self.assertFalse(verification_payload["tests_executed"])
                self.assertIn(verification_payload["status"], {"passed", "passed_with_skipped_checks", "passed_with_warnings"})

                # The verification tool must surface whitespace errors as a
                # structured failed check instead of failing the whole call.
                (project / "README.md").write_text("Temporary test project.  \n", encoding="utf-8")
                whitespace = await client.call_tool(
                    "verify_project",
                    {"project": "SampleProject"},
                )
                self.assertFalse(whitespace.is_error, whitespace.content)
                whitespace_payload = tool_payload(whitespace)
                self.assertFalse(whitespace_payload["passed"])
                self.assertEqual(whitespace_payload["status"], "failed")
                (project / "README.md").write_text("Temporary test project.\n", encoding="utf-8")

                # No GitHub remote is configured in this isolated repository.
                # PR tools must fail closed before attempting authentication/network access.
                no_remote = await client.call_tool(
                    "git_list_pull_requests",
                    {"project": "SampleProject"},
                )
                self.assertTrue(no_remote.is_error)
                self.assertIn("origin", str(no_remote.content).lower())

                no_remote_create = await client.call_tool(
                    "git_create_pull_request",
                    {
                        "project": "SampleProject",
                        "title": "Test PR",
                        "head": "feature/smoke",
                    },
                )
                self.assertTrue(no_remote_create.is_error)
                self.assertIn("origin", str(no_remote_create.content).lower())


if __name__ == "__main__":
    unittest.main()
