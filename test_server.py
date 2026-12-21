"""Integration tests for the VS Code MCP Bridge."""

import atexit
import asyncio
import os
import shutil
import stat
import subprocess
import sys
import uuid
from collections.abc import Callable
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

import server as bridge_server


PROJECT_DIR = Path(__file__).resolve().parent
SERVER_FILE = PROJECT_DIR / "server.py"

def remove_temporary_tree(path: Path) -> None:
    """Remove a test-owned directory and report cleanup failures."""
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
        raise OSError(f"Temporary MCP test directory was not removed: {path}")


TEST_CONTENT = (
    "Hello from the VS Code MCP Bridge!\n"
    "Unique search marker: MCP_BRIDGE_INTEGRATION_TEST"
)


async def main():
    # Keep the MCP server workspace aligned with this checkout. CI may set
    # MCP_WORKSPACE_ROOT to a separate temporary directory for other tests;
    # this integration test creates fixtures directly under PROJECT_DIR.
    server_environment = os.environ.copy()
    server_environment["MCP_WORKSPACE_ROOT"] = str(PROJECT_DIR.parent.resolve())

    parameters = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_FILE)],
        cwd=str(PROJECT_DIR),
        env=server_environment,
    )

    test_directory = f"mcp-test-{uuid.uuid4().hex[:8]}"
    test_file = f"{test_directory}/hello.txt"
    test_root = PROJECT_DIR / test_directory
    def cleanup_test_root() -> None:
        remove_temporary_tree(test_root)

    atexit.register(cleanup_test_root)

    print("Connecting to MCP server over STDIO...")

    async with Client(server=parameters) as client:
        print("\nConnected successfully!")

        # 1. Discover registered tools
        print("\nDiscovering tools...")

        tools = await client.list_tools()

        for tool in tools.tools:
            print(f"- {tool.name}: {tool.description}")

        tool_names = {tool.name for tool in tools.tools}

        expected_tools = {
            "create_project",
            "list_projects",
            "list_files",
            "read_file",
            "create_directory",
            "write_file",
            "search_files",
            "search_text",
            "get_project_tree",
            "get_file_info",
            "vscode_diagnostics",
            "vscode_diagnostic_summary",
            "git_status",
            "git_diff",
            "git_log",
            "git_branch",
            "git_show",
            "git_add",
            "git_commit",
            "git_push",
            "git_create_branch",
            "git_switch_branch",
            "git_delete_branch",
            "git_list_pull_requests",
            "git_get_pull_request",
            "git_create_pull_request",
            "verify_project",
        }

        missing_tools = expected_tools - tool_names

        assert not missing_tools, f"Missing tools: {missing_tools}"


        print(f"\nAll {len(expected_tools)} expected tools discovered!")

        # 1b. Diagnostics tools must remain usable even before the companion
        # VS Code extension has produced its first snapshot.
        diagnostic_summary = await client.call_tool(
            "vscode_diagnostic_summary",
            {"project": "VSCode-MCP-Bridge"},
        )
        assert not diagnostic_summary.is_error, diagnostic_summary.content
        diagnostic_details = await client.call_tool(
            "vscode_diagnostics",
            {"project": "VSCode-MCP-Bridge", "severity": "error"},
        )
        assert not diagnostic_details.is_error, diagnostic_details.content

        # 2. Exercise every read-only Git tool against this repository.
        print("\nTesting read-only Git tools...")

        git_checks = [
            ("git_status", {"project": "VSCode-MCP-Bridge"}),
            ("git_diff", {"project": "VSCode-MCP-Bridge"}),
            ("git_log", {"project": "VSCode-MCP-Bridge", "max_count": 1}),
            ("git_branch", {"project": "VSCode-MCP-Bridge"}),
            ("git_show", {"project": "VSCode-MCP-Bridge", "commit": "HEAD"}),
        ]

        for tool_name, arguments in git_checks:
            result = await client.call_tool(tool_name, arguments)
            assert not result.is_error, (
                f"{tool_name} failed: {result.content}"
            )

        print("All five read-only Git tools completed successfully!")

        # Validate write-tool rejection paths without changing the repository.
        print("\nTesting Git write-tool validation...")
        invalid_add = await client.call_tool(
            "git_add",
            {"project": "VSCode-MCP-Bridge", "paths": [".."]},
        )
        assert invalid_add.is_error, "git_add accepted a traversal path."
        invalid_commit = await client.call_tool(
            "git_commit",
            {"project": "VSCode-MCP-Bridge", "message": "   "},
        )
        assert invalid_commit.is_error, "git_commit accepted an empty message."
        print("Git write-tool validation passed!")

        # 3. Invalid Git inputs must return intentional, descriptive errors.
        print("\nTesting Git input validation...")

        invalid_git_checks = [
            (
                "git_status",
                {"project": ".."},
                "Invalid project name.",
            ),
            (
                "git_diff",
                {"project": "VSCode-MCP-Bridge", "path": ".."},
                "Parent-directory traversal is not permitted.",
            ),
            (
                "git_show",
                {"project": "VSCode-MCP-Bridge", "commit": "--all"},
                "Invalid commit reference.",
            ),
        ]

        for tool_name, arguments, expected_message in invalid_git_checks:
            result = await client.call_tool(tool_name, arguments)
            result_text = str(result.content)
            assert result.is_error, (
                f"{tool_name} unexpectedly accepted invalid input: {result}"
            )
            assert expected_message in result_text, (
                f"{tool_name} returned an unexpected error: {result_text}"
            )

        print("All three invalid Git inputs were safely rejected with clear errors!")

        # A missing parent directory must return a clear validation error,
        # not leak a FileNotFoundError traceback from pathlib.
        missing_parent = await client.call_tool(
            "write_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": f"{test_directory}/missing-parent/file.txt",
                "content": "This must not be created.",
            },
        )
        assert missing_parent.is_error, (
            "write_file unexpectedly accepted a path with a missing parent."
        )
        missing_parent_text = str(missing_parent.content)
        assert "Parent directory does not exist" in missing_parent_text, (
            f"write_file returned an unclear missing-parent error: {missing_parent_text}"
        )

        # 2. List coding projects
        print("\nTesting list_projects...")

        projects = await client.call_tool("list_projects", {})

        assert not projects.is_error, projects.content
        print(projects.structured_content or projects.content)

        # 3. Inspect this bridge project
        print("\nTesting list_files...")

        files = await client.call_tool(
            "list_files",
            {
                "project": "VSCode-MCP-Bridge",
                "subpath": ".",
                "max_depth": 2,
            },
        )

        assert not files.is_error, files.content
        print(files.structured_content or files.content)

        # 4. Read the server source
        print("\nTesting read_file...")

        source = await client.call_tool(
            "read_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": "server.py",
            },
        )

        assert not source.is_error, source.content
        print("Successfully read server.py!")

        # 5. Create a test directory
        print("\nTesting create_directory...")

        directory = await client.call_tool(
            "create_directory",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_directory,
            },
        )

        assert not directory.is_error, directory.content
        print(directory.content)

        # 6. Create a test file
        print("\nTesting write_file...")

        created = await client.call_tool(
            "write_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_file,
                "content": TEST_CONTENT,
            },
        )

        assert not created.is_error, created.content
        print(created.content)

        # Add controlled fixtures for search-limit and file-safety checks.
        fixture_root = PROJECT_DIR / test_directory
        (fixture_root / "hello-second.txt").write_text(
            "A second filename-search match.\n", encoding="utf-8"
        )
        (fixture_root / ".env").write_text(
            "TEST_SECRET=must-not-be-readable\n", encoding="utf-8"
        )
        (fixture_root / "oversized.txt").write_bytes(b"x" * (1024 * 1024 + 1))

        # Windows directory junctions are not reported by is_symlink().
        # Ensure recursive scans never follow a junction outside the project.
        junction_target = PROJECT_DIR.parent / f"mcp-junction-target-{uuid.uuid4().hex[:8]}"
        junction_target.mkdir()
        # Use a per-run marker so the text-search regression test cannot
        # match its own source code while searching the outside target.
        junction_secret = f"MCP_BRIDGE_JUNCTION_LEAK_{uuid.uuid4().hex}"
        (junction_target / "junction-secret.txt").write_text(
            junction_secret, encoding="utf-8"
        )
        junction_path = fixture_root / "outside-junction"
        def cleanup_junction() -> None:
            # Remove the junction itself first; never recursively walk through it.
            try:
                junction_path.rmdir()
            except FileNotFoundError:
                pass
            remove_temporary_tree(junction_target)

        atexit.register(cleanup_junction)
        junction_result = subprocess.run(
            [
                "cmd", "/c", "mklink", "/J",
                str(junction_path), str(junction_target),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert junction_result.returncode == 0, (
            "Could not create a Windows directory junction for the security test: "
            f"{junction_result.stderr or junction_result.stdout}"
        )

        # Capture the exact filesystem view in the parent test process.
        # This distinguishes a walker failure from a subprocess mismatch.
        junction_metadata = junction_path.lstat()
        direct_junction_matches = [
            str(path)
            for path in bridge_server.iter_project_files(PROJECT_DIR)
            if path.name == "junction-secret.txt"
        ]
        print(
            "Junction diagnostics:",
            {
                "path": str(junction_path),
                "file_attributes": getattr(junction_metadata, "st_file_attributes", None),
                "mode": junction_metadata.st_mode,
                "is_link_or_junction": bridge_server.is_link_or_junction(junction_path),
                "direct_walker_matches": direct_junction_matches,
                "workspace_root": str(bridge_server.WORKSPACE_ROOT),
            },
        )

        # 7. Read and verify the newly created file
        print("\nTesting read_file with the new file...")

        verification = await client.call_tool(
            "read_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_file,
            },
        )

        assert not verification.is_error, verification.content

        result_text = str(
            verification.structured_content or verification.content
        )

        assert "MCP_BRIDGE_INTEGRATION_TEST" in result_text
        print("Written content verified!")

        # 8. Test filename search
        print("\nTesting search_files...")

        filename_results = await client.call_tool(
            "search_files",
            {
                "query": "hello.txt",
                "project": "VSCode-MCP-Bridge",
                "max_results": 20,
            },
        )

        assert not filename_results.is_error, filename_results.content

        filename_text = str(
            filename_results.structured_content
            or filename_results.content
        )

        assert "hello.txt" in filename_text
        assert test_directory in filename_text

        print("Filename search found the test file!")

        # Junction targets must be excluded from recursive filename and text scans.
        junction_filename_results = await client.call_tool(
            "search_files",
            {
                "query": "junction-secret.txt",
                "project": "VSCode-MCP-Bridge",
                "max_results": 20,
            },
        )
        assert not junction_filename_results.is_error, (
            junction_filename_results.content
        )
        junction_payload = junction_filename_results.structured_content
        if not isinstance(junction_payload, dict):
            import json

            junction_text = "{}"
            for item in junction_filename_results.content:
                candidate = getattr(item, "text", None)
                if getattr(item, "type", None) == "text" and isinstance(
                    candidate, str
                ):
                    junction_text = candidate
                    break
            junction_payload = json.loads(junction_text)

        assert isinstance(junction_payload, dict), (
            f"Unexpected search_files response: {junction_payload!r}"
        )
        assert "junction-secret.txt" not in {
            str(item.get("path", ""))
            for item in junction_payload.get("results", [])
            if isinstance(item, dict)
        }, (
            "search_files returned the external junction target: "
            f"{junction_payload.get('results', [])!r}"
        )

        junction_text_results = await client.call_tool(
            "search_text",
            {
                "query": junction_secret,
                "project": "VSCode-MCP-Bridge",
                "case_sensitive": True,
                "max_results": 20,
            },
        )
        assert not junction_text_results.is_error, junction_text_results.content
        junction_text_payload = junction_text_results.structured_content
        if not isinstance(junction_text_payload, dict):
            import json

            junction_text_response = "{}"
            for item in junction_text_results.content:
                candidate = getattr(item, "text", None)
                if getattr(item, "type", None) == "text" and isinstance(
                    candidate, str
                ):
                    junction_text_response = candidate
                    break
            junction_text_payload = json.loads(junction_text_response)

        assert isinstance(junction_text_payload, dict), (
            f"Unexpected search_text response: {junction_text_payload!r}"
        )
        junction_text_matches = junction_text_payload.get("results", [])
        assert not any(
            isinstance(item, dict)
            and junction_secret in str(item.get("snippet", ""))
            for item in junction_text_matches
        ), (
            "search_text returned content from the external junction target: "
            f"{junction_text_matches!r}"
        )

        # Direct access and the two directory-listing tools must reject or
        # omit the junction itself, not just avoid traversing it in searches.
        junction_read = await client.call_tool(
            "read_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": f"{test_directory}/outside-junction/junction-secret.txt",
            },
        )
        assert junction_read.is_error, "read_file followed an external directory junction"

        junction_write = await client.call_tool(
            "write_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": f"{test_directory}/outside-junction/should-not-exist.txt",
                "content": "This must not escape the project.",
            },
        )
        assert junction_write.is_error, (
            "write_file followed an external directory junction."
        )

        junction_create = await client.call_tool(
            "create_directory",
            {
                "project": "VSCode-MCP-Bridge",
                "path": f"{test_directory}/outside-junction/should-not-exist",
            },
        )
        assert junction_create.is_error, (
            "create_directory followed an external directory junction."
        )

        junction_listing = await client.call_tool(
            "list_files",
            {
                "project": "VSCode-MCP-Bridge",
                "subpath": test_directory,
                "max_depth": 2,
            },
        )
        assert not junction_listing.is_error, junction_listing.content
        assert "outside-junction" not in str(
            junction_listing.structured_content or junction_listing.content
        ), "list_files exposed a directory junction"

        junction_tree = await client.call_tool(
            "get_project_tree",
            {
                "project": "VSCode-MCP-Bridge",
                "subpath": test_directory,
                "max_depth": 2,
            },
        )
        assert not junction_tree.is_error, junction_tree.content
        assert "outside-junction" not in str(
            junction_tree.structured_content or junction_tree.content
        ), "get_project_tree exposed a directory junction"

        print("Directory-junction traversal protections passed!")

        limited_filename_results = await client.call_tool(
            "search_files",
            {
                "query": "hello",
                "project": "VSCode-MCP-Bridge",
                "max_results": 1,
            },
        )
        assert not limited_filename_results.is_error, limited_filename_results.content
        limited_filename_data = (
            limited_filename_results.structured_content
            or limited_filename_results.content
        )
        limited_filename_text = str(limited_filename_data).lower()
        assert '"truncated": true' in limited_filename_text, (
            "Filename search did not report truncation when another match exists."
        )

        # 9. Verify traversal, sensitive-file, and oversized-file protections.
        print("\nTesting file-access safety...")
        unsafe_reads = [
            ("../README.md", "traversal"),
            (f"{test_directory}/.env", "sensitive file"),
            (f"{test_directory}/oversized.txt", "oversized file"),
        ]
        for unsafe_path, description in unsafe_reads:
            rejected = await client.call_tool(
                "read_file",
                {"project": "VSCode-MCP-Bridge", "path": unsafe_path},
            )
            assert rejected.is_error, (
                f"read_file accepted an unsafe {description}: {unsafe_path}"
            )
        print("Traversal, sensitive-file, and oversized-file checks passed!")

        # 10. Test text search
        print("\nTesting search_text...")

        text_results = await client.call_tool(
            "search_text",
            {
                "query": "MCP_BRIDGE_INTEGRATION_TEST",
                "project": "VSCode-MCP-Bridge",
                "case_sensitive": True,
                "max_results": 20,
            },
        )

        assert not text_results.is_error, text_results.content

        text_result = str(
            text_results.structured_content or text_results.content
        )

        assert "MCP_BRIDGE_INTEGRATION_TEST" in text_result
        assert "hello.txt" in text_result
        assert "line" in text_result

        print("Text search found the marker and its line number!")

        # 10. Test project tree
        print("\nTesting get_project_tree...")

        tree = await client.call_tool(
            "get_project_tree",
            {
                "project": "VSCode-MCP-Bridge",
                "subpath": ".",
                "max_depth": 2,
            },
        )

        assert not tree.is_error, tree.content

        tree_text = str(
            tree.structured_content or tree.content
        )

        assert test_directory in tree_text
        assert "hello.txt" in tree_text

        print("Project tree contains the test directory and file!")

        # 11. Test file metadata
        print("\nTesting get_file_info...")

        info = await client.call_tool(
            "get_file_info",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_file,
            },
        )

        assert not info.is_error, info.content

        info_text = str(
            info.structured_content or info.content
        )

        assert "hello.txt" in info_text
        assert "size_bytes" in info_text
        assert "modified" in info_text

        print("File metadata verified!")

        # 12. Verify overwrite protection
        print("\nTesting overwrite protection...")

        protected = await client.call_tool(
            "write_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_file,
                "content": "This should not overwrite the original.",
            },
        )

        assert protected.is_error, (
            "Overwrite protection failed: existing file was overwritten."
        )

        print("Overwrite protection passed!")

        # 13. Verify explicit overwrite permission
        print("\nTesting explicit overwrite...")

        updated = await client.call_tool(
            "write_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_file,
                "content": "Updated successfully!",
                "overwrite": True,
            },
        )

        assert not updated.is_error, updated.content
        print("Explicit overwrite passed!")

        # 14. Verify the updated content
        print("\nVerifying updated content...")

        final_read = await client.call_tool(
            "read_file",
            {
                "project": "VSCode-MCP-Bridge",
                "path": test_file,
            },
        )

        assert not final_read.is_error, final_read.content

        final_text = str(
            final_read.structured_content or final_read.content
        )

        assert "Updated successfully!" in final_text
        print("Updated content verified!")


    cleanup_junction()
    atexit.unregister(cleanup_junction)
    cleanup_test_root()
    atexit.unregister(cleanup_test_root)
    print("\nAll MCP integration tests passed!")
    print("Temporary test directory removed and verified.")


if __name__ == "__main__":
    asyncio.run(main())
