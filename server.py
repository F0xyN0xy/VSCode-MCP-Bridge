"""VS Code MCP Bridge — restricted workspace inspection and read/write server."""

import os
import tempfile
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

WORKSPACE_ROOT = Path(
    os.environ.get(
        "MCP_WORKSPACE_ROOT",
        str(Path.home() / "Documents" / "Coding"),
    )
).resolve(strict=True)

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
}

MAX_FILE_SIZE = 1024 * 1024  # 1 MB
MAX_LIST_ENTRIES = 500
MAX_SEARCH_RESULTS = 100
MAX_SEARCH_FILES = 10_000  # Maximum files inspected by either search tool
MAX_SEARCH_BYTES = 50 * 1024 * 1024  # 50 MB per text search
MAX_TREE_DEPTH = 5

server = MCPServer(
    name="vscode-mcp-bridge",
    version="0.8.0",
    instructions=(
        "Development workspace bridge. "
        "All paths must remain inside Documents/Coding. "
        "Only direct child project directories are accessible. "
        "Generated directories, symbolic links and credential-sensitive "
        "files are excluded. Write operations are restricted to project "
        "directories. Never attempt to access files outside this workspace."
    ),
)


# ---------------------------------------------------------------------------
# Path and security helpers
# ---------------------------------------------------------------------------

def get_project(project: str) -> Path:
    """Resolve a direct child project of the workspace."""

    if not project or project in {".", ".."}:
        raise ValueError("Invalid project name.")

    if Path(project).name != project or "/" in project or "\\" in project:
        raise ValueError("Provide a project folder name, not a path.")

    raw_candidate = WORKSPACE_ROOT / project
    if raw_candidate.is_symlink():
        raise ValueError("Project directories cannot be symbolic links.")

    candidate = raw_candidate.resolve(strict=True)

    if not candidate.is_relative_to(WORKSPACE_ROOT):
        raise ValueError("Project is outside the permitted workspace.")

    if candidate.parent != WORKSPACE_ROOT or not candidate.is_dir():
        raise ValueError("Project must be a direct child directory.")

    return candidate


def get_project_roots(project: str | None = None) -> list[tuple[str, Path]]:
    """Return one project or all permitted direct child projects."""

    if project is not None:
        return [(project, get_project(project))]

    roots = []

    for item in sorted(WORKSPACE_ROOT.iterdir(), key=lambda p: p.name.casefold()):
        if item.name.startswith(".") or item.name.lower() in IGNORED_DIRS:
            continue

        if item.is_symlink() or not item.is_dir():
            continue

        roots.append((item.name, item))

    return roots


def is_ignored_directory(name: str) -> bool:
    return name.lower() in IGNORED_DIRS


def is_sensitive_file(path: Path) -> bool:
    """Avoid exposing or modifying common credential files."""

    name = path.name.lower()

    safe_env_examples = {
        ".env.example",
        ".env.sample",
        ".env.template",
        ".env.dist",
    }

    if name in safe_env_examples:
        return False

    blocked_names = {
        ".env",
        ".npmrc",
        ".pypirc",
        "credentials.json",
        "secrets.json",
    }

    if name in blocked_names:
        return True

    if name.startswith(".env."):
        return True

    if name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
        return True

    if name.startswith(("id_rsa", "id_ed25519")):
        return True

    return False


def resolve_inside(base: Path, relative_path: str) -> Path:
    """Resolve an existing path while rejecting traversal and symlinks."""

    requested = Path(relative_path or ".")

    if requested.is_absolute():
        raise ValueError("Absolute paths are not permitted.")

    if ".." in requested.parts:
        raise ValueError("Parent-directory traversal is not permitted.")

    current = base

    for part in requested.parts:
        if part == ".":
            continue

        if is_ignored_directory(part):
            raise ValueError("Access to this directory is excluded.")

        current = current / part

        if current.is_symlink():
            raise ValueError("Access through symbolic links is blocked.")

    try:
        candidate = current.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ToolError("The requested path does not exist.") from exc
    except OSError as exc:
        raise ToolError("The requested path could not be resolved.") from exc

    if not candidate.is_relative_to(base):
        raise ValueError("Path escapes the permitted directory.")

    return candidate


def resolve_write_target(base: Path, relative_path: str) -> Path:
    """Resolve a new or existing file without allowing workspace escape."""

    requested = Path(relative_path)

    if not relative_path or requested.is_absolute():
        raise ValueError("Provide a relative path.")

    if ".." in requested.parts:
        raise ValueError("Parent-directory traversal is not permitted.")

    if any(is_ignored_directory(part) for part in requested.parts):
        raise ValueError("Writing to excluded directories is blocked.")

    # Validate each parent component before resolving the complete path.
    # This turns missing parents into a clear tool error rather than leaking
    # a pathlib FileNotFoundError through the MCP server.
    current = base
    for part in requested.parent.parts:
        if part == ".":
            continue
        current = current / part

        if current.is_symlink():
            raise ToolError("Writing through symbolic links is blocked.")
        if not current.exists():
            raise ToolError(
                "Parent directory does not exist. Create it first with create_directory."
            )
        if not current.is_dir():
            raise ToolError("A parent path component is not a directory.")

    try:
        parent = current.resolve(strict=True)
    except OSError as exc:
        raise ToolError("The parent directory could not be resolved.") from exc

    if not parent.is_dir() or not parent.is_relative_to(base):
        raise ToolError("Parent directory is outside the permitted project.")

    target = parent / requested.name

    if target.is_symlink():
        raise ValueError("Writing through symbolic links is blocked.")

    if not target.resolve(strict=False).is_relative_to(base):
        raise ValueError("Target escapes the permitted project.")

    if is_sensitive_file(target):
        raise ValueError("Writing to credential-sensitive files is blocked.")

    return target


def iter_project_files(
    project_root: Path,
    on_error=None,
):
    """Yield regular, permitted files without following symbolic links."""

    for current, dirs, files in os.walk(
        project_root,
        topdown=True,
        followlinks=False,
        onerror=on_error,
    ):
        current_path = Path(current)

        dirs[:] = sorted(
            directory
            for directory in dirs
            if not is_ignored_directory(directory)
            and not (current_path / directory).is_symlink()
        )

        for filename in sorted(files, key=str.casefold):
            file_path = current_path / filename

            if file_path.is_symlink() or is_sensitive_file(file_path):
                continue

            yield file_path


def validate_result_limit(max_results: int) -> None:
    if not 1 <= max_results <= MAX_SEARCH_RESULTS:
        raise ValueError(
            f"max_results must be between 1 and {MAX_SEARCH_RESULTS}."
        )


# ---------------------------------------------------------------------------
# Existing tools
# ---------------------------------------------------------------------------

@server.tool()
def list_projects() -> list[dict[str, str]]:
    """List project directories directly inside Documents/Coding."""

    return [
        {"name": name, "path": str(path)}
        for name, path in get_project_roots()
    ]


@server.tool()
def list_files(
    project: str,
    subpath: str = ".",
    max_depth: int = 2,
) -> dict:
    """List files and directories in a project."""

    if not 0 <= max_depth <= MAX_TREE_DEPTH:
        raise ValueError(
            f"max_depth must be between 0 and {MAX_TREE_DEPTH}."
        )

    project_root = get_project(project)
    base = resolve_inside(project_root, subpath)

    if not base.is_dir():
        raise ValueError("The requested path is not a directory.")

    entries = []
    truncated = False
    skipped_directories = 0

    def on_walk_error(_error):
        nonlocal skipped_directories
        skipped_directories += 1

    for current, dirs, files in os.walk(
        base,
        topdown=True,
        followlinks=False,
        onerror=on_walk_error,
    ):
        current_path = Path(current)
        depth = len(current_path.relative_to(base).parts)

        dirs[:] = sorted(
            directory
            for directory in dirs
            if not is_ignored_directory(directory)
            and not (current_path / directory).is_symlink()
        )

        if depth >= max_depth:
            dirs[:] = []

        for directory in dirs:
            if len(entries) >= MAX_LIST_ENTRIES:
                truncated = True
                break

            entries.append({
                "type": "directory",
                "path": str(
                    (current_path / directory).relative_to(project_root)
                ),
            })

        if truncated:
            break

        for filename in sorted(files, key=str.casefold):
            file_path = current_path / filename

            if file_path.is_symlink() or is_sensitive_file(file_path):
                continue

            if len(entries) >= MAX_LIST_ENTRIES:
                truncated = True
                break

            try:
                size = file_path.stat().st_size
            except OSError:
                continue

            entries.append({
                "type": "file",
                "path": str(file_path.relative_to(project_root)),
                "size_bytes": size,
            })

        if truncated:
            break

    return {
        "project": project,
        "directory": str(base.relative_to(project_root)),
        "entries": entries,
        "truncated": truncated,
        "skipped_directories": skipped_directories,
    }


@server.tool()
def read_file(project: str, path: str) -> dict[str, str | int]:
    """Read a UTF-8 text file inside a project."""

    project_root = get_project(project)
    target = resolve_inside(project_root, path)

    if not target.is_file():
        raise ValueError("The requested path is not a file.")

    if is_sensitive_file(target):
        raise ValueError("Reading this credential-sensitive file is blocked.")

    # Read at most one byte beyond the limit so a file that grows after
    # validation cannot cause an unbounded read.
    try:
        with target.open("rb") as file:
            raw_content = file.read(MAX_FILE_SIZE + 1)
    except OSError as exc:
        raise ValueError("The requested file could not be read.") from exc

    if len(raw_content) > MAX_FILE_SIZE:
        raise ValueError("File exceeds the 1 MB read limit.")

    try:
        content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("File is not valid UTF-8 text.") from exc

    size = len(raw_content)

    return {
        "project": project,
        "path": str(target.relative_to(project_root)),
        "size_bytes": size,
        "content": content,
    }


@server.tool()
def create_directory(project: str, path: str) -> dict[str, str]:
    """Create one new directory inside a project."""

    project_root = get_project(project)
    target = resolve_write_target(project_root, path)

    if target.exists():
        raise FileExistsError("The target already exists.")

    target.mkdir()

    return {
        "status": "created",
        "project": project,
        "path": str(target.relative_to(project_root)),
    }


@server.tool()
def write_file(
    project: str,
    path: str,
    content: str,
    overwrite: bool = False,
) -> dict[str, str | int]:
    """Create or update a UTF-8 text file inside a project.

    Existing files are protected unless overwrite=True is supplied.
    Maximum content size: 1 MB.
    """

    project_root = get_project(project)
    target = resolve_write_target(project_root, path)

    encoded = content.encode("utf-8")

    if len(encoded) > MAX_FILE_SIZE:
        raise ValueError("Content exceeds the 1 MB write limit.")

    if target.exists() and not target.is_file():
        raise ValueError("Target exists and is not a regular file.")

    if target.exists() and not overwrite:
        raise FileExistsError(
            "File already exists. Set overwrite=True to replace it."
        )

    if target.exists():
        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="",
                dir=target.parent,
                prefix=".mcp-tmp-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary.write(content)
                temporary_path = Path(temporary.name)

            os.replace(temporary_path, target)

        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink(missing_ok=True)

        action = "updated"

    else:
        with target.open("x", encoding="utf-8", newline="") as file:
            file.write(content)

        action = "created"

    return {
        "status": action,
        "project": project,
        "path": str(target.relative_to(project_root)),
        "size_bytes": len(encoded),
    }


# ---------------------------------------------------------------------------
# New workspace inspection tools
# ---------------------------------------------------------------------------

@server.tool()
def search_files(
    query: str,
    project: str | None = None,
    max_results: int = 50,
) -> dict:
    """Find files whose names contain a search string.

    Searches all projects by default. Optionally restrict to one project.
    Generated directories, symbolic links and sensitive files are skipped.
    Scanning is capped at 10,000 files per request.
    """

    query = query.strip()

    if not query:
        raise ValueError("Search query cannot be empty.")

    validate_result_limit(max_results)

    needle = query.casefold()
    results = []
    scanned_files = 0
    skipped_directories = 0
    truncated = False

    def on_walk_error(_error):
        nonlocal skipped_directories
        skipped_directories += 1

    for project_name, project_root in get_project_roots(project):
        for file_path in iter_project_files(project_root, on_error=on_walk_error):
            if scanned_files >= MAX_SEARCH_FILES:
                truncated = True
                break

            scanned_files += 1

            if needle not in file_path.name.casefold():
                continue

            try:
                size = file_path.stat().st_size
            except OSError:
                continue

            if len(results) >= max_results:
                truncated = True
                break

            results.append({
                "project": project_name,
                "path": str(file_path.relative_to(project_root)),
                "size_bytes": size,
            })

        if truncated:
            break

    return {
        "query": query,
        "results": results,
        "result_count": len(results),
        "scanned_files": scanned_files,
        "scan_limit": MAX_SEARCH_FILES,
        "skipped_directories": skipped_directories,
        "truncated": truncated,
    }


@server.tool()
def search_text(
    query: str,
    project: str | None = None,
    case_sensitive: bool = False,
    max_results: int = 50,
) -> dict:
    """Search text inside UTF-8 files and return matching line numbers.

    Files larger than 1 MB are skipped. Each search inspects at most 10,000
    files; text search also has a 50 MB read budget. Results contain short
    matching snippets.
    """

    query = query.strip()

    if not query:
        raise ValueError("Search query cannot be empty.")

    validate_result_limit(max_results)

    needle = query if case_sensitive else query.casefold()

    results = []
    scanned_files = 0
    scanned_bytes = 0
    skipped_large_files = 0
    skipped_non_text_files = 0
    skipped_directories = 0
    truncated = False

    def on_walk_error(_error):
        nonlocal skipped_directories
        skipped_directories += 1

    for project_name, project_root in get_project_roots(project):
        for file_path in iter_project_files(project_root, on_error=on_walk_error):
            if scanned_files >= MAX_SEARCH_FILES:
                truncated = True
                break

            scanned_files += 1

            try:
                size = file_path.stat().st_size
            except OSError:
                continue

            if size > MAX_FILE_SIZE:
                skipped_large_files += 1
                continue

            remaining_budget = MAX_SEARCH_BYTES - scanned_bytes
            if remaining_budget <= 0:
                truncated = True
                break

            try:
                # Bound the actual read, not only the earlier stat() result.
                with file_path.open("rb") as file:
                    raw_content = file.read(min(MAX_FILE_SIZE, remaining_budget) + 1)
            except OSError:
                skipped_non_text_files += 1
                continue

            if len(raw_content) > MAX_FILE_SIZE:
                skipped_large_files += 1
                continue

            if len(raw_content) > remaining_budget:
                truncated = True
                break

            scanned_bytes += len(raw_content)

            try:
                content = raw_content.decode("utf-8-sig")
            except UnicodeDecodeError:
                skipped_non_text_files += 1
                continue

            for line_number, line in enumerate(content.splitlines(), start=1):
                haystack = line if case_sensitive else line.casefold()

                if needle not in haystack:
                    continue

                if len(results) >= max_results:
                    truncated = True
                    break

                snippet = line.strip()

                if len(snippet) > 300:
                    snippet = snippet[:297] + "..."

                results.append({
                    "project": project_name,
                    "path": str(file_path.relative_to(project_root)),
                    "line": line_number,
                    "snippet": snippet,
                })

            if truncated:
                break

        if truncated:
            break

    return {
        "query": query,
        "case_sensitive": case_sensitive,
        "results": results,
        "result_count": len(results),
        "scanned_files": scanned_files,
        "scanned_bytes": scanned_bytes,
        "scan_limit": MAX_SEARCH_FILES,
        "skipped_large_files": skipped_large_files,
        "skipped_non_text_files": skipped_non_text_files,
        "skipped_directories": skipped_directories,
        "truncated": truncated,
    }


@server.tool()
def get_project_tree(
    project: str,
    subpath: str = ".",
    max_depth: int = 3,
) -> dict:
    """Return a readable directory tree for a project or subdirectory."""

    if not 0 <= max_depth <= MAX_TREE_DEPTH:
        raise ValueError(
            f"max_depth must be between 0 and {MAX_TREE_DEPTH}."
        )

    project_root = get_project(project)
    base = resolve_inside(project_root, subpath)

    if not base.is_dir():
        raise ValueError("The requested path is not a directory.")

    tree_lines = [base.name if base != project_root else project]
    truncated = False

    # Each entry: directory, prefix for its children, depth.
    stack = [(base, "", 0)]
    entry_count = 0

    while stack:
        current, prefix, depth = stack.pop()

        if depth >= max_depth:
            continue

        try:
            children = sorted(
                (
                    child for child in current.iterdir()
                    if not child.is_symlink()
                    and (
                        child.is_dir()
                        or (
                            child.is_file()
                            and not is_sensitive_file(child)
                        )
                    )
                    and not (
                        child.is_dir()
                        and is_ignored_directory(child.name)
                    )
                ),
                key=lambda child: (not child.is_dir(), child.name.casefold()),
            )
        except OSError:
            continue

        directories_to_visit = []

        for index, child in enumerate(children):
            if entry_count >= MAX_LIST_ENTRIES:
                truncated = True
                break

            is_last = index == len(children) - 1
            branch = "└── " if is_last else "├── "
            tree_lines.append(prefix + branch + child.name + (
                "/" if child.is_dir() else ""
            ))
            entry_count += 1

            if child.is_dir():
                next_prefix = prefix + ("    " if is_last else "│   ")
                directories_to_visit.append(
                    (child, next_prefix, depth + 1)
                )

        if truncated:
            break

        # Reverse so the first directory is processed first.
        stack.extend(reversed(directories_to_visit))

    return {
        "project": project,
        "directory": str(base.relative_to(project_root)),
        "tree": "\n".join(tree_lines),
        "entries": entry_count,
        "truncated": truncated,
    }


@server.tool()
def get_file_info(project: str, path: str) -> dict:
    """Return basic metadata about a file without reading its contents."""

    project_root = get_project(project)
    target = resolve_inside(project_root, path)

    if not target.is_file():
        raise ValueError("The requested path is not a file.")

    if is_sensitive_file(target):
        raise ValueError("Access to this credential-sensitive file is blocked.")

    stat = target.stat()

    return {
        "project": project,
        "path": str(target.relative_to(project_root)),
        "name": target.name,
        "extension": target.suffix.lower(),
        "size_bytes": stat.st_size,
        "modified": datetime.fromtimestamp(
            stat.st_mtime
        ).astimezone().isoformat(),
        "is_empty": stat.st_size == 0,
    }


from git_tools import register_git_tools

register_git_tools(server, get_project, resolve_inside)


# Read-only integration with the companion VS Code extension.
from vscode_diagnostics import register_vscode_diagnostics_tools

register_vscode_diagnostics_tools(server, get_project)


if __name__ == "__main__":
    server.run(transport="stdio")
