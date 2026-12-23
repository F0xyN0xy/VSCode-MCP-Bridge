"""VS Code MCP Bridge — restricted workspace inspection and read/write server."""

import os
import stat
import tempfile
from datetime import datetime
from pathlib import Path

from bridge_manager import __version__
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from tool_errors import user_facing_errors

from activity_log import activity_logged


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# A clean installation should still be able to start when the default
# workspace has not been created yet. Explicitly configured paths must exist.
_configured_workspace_root = os.environ.get("MCP_WORKSPACE_ROOT")
if _configured_workspace_root:
    WORKSPACE_ROOT = Path(_configured_workspace_root).expanduser().resolve(strict=True)
else:
    WORKSPACE_ROOT = (Path.home() / "Documents" / "Coding").resolve(strict=False)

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
    version=__version__,
    instructions=(
        "Development workspace bridge. "
        "All paths must remain inside Documents/Coding. "
        "Only direct child project directories are accessible. "
        "The create_project tool may create a new direct child project directory. "
        "Generated directories, symbolic links, junctions, and credential-sensitive "
        "files are excluded. Write operations are restricted to the workspace root "
        "or selected project directories. Never attempt to access files outside "
        "this workspace. After editing project files, call verify_project before "
        "reporting the task complete. Clearly report its results and state that "
        "project tests/builds were not run unless you actually ran them separately. "
        "Never claim that unexecuted checks passed. Only create GitHub pull requests "
        "or delete local branches when the user explicitly requested that action. "
        "Never merge a pull request unless the user explicitly requests and approves it. " "The VS Code companion extension can report editor focus, open/close workspace tabs, and visibly type file contents. Use vscode_type_text when visible editing is desired; it automatically falls back to a safe immediate file write when VS Code is not focused. For Godot projects, call godot_list_tools first to discover the tools in the project .vscode/mcp.json, then use godot_call_tool with a listed tool name and its schema. Godot calls may modify project files or live editor state."
    ),
)


# ---------------------------------------------------------------------------
# Path and security helpers
# ---------------------------------------------------------------------------

def is_link_or_junction(path: Path) -> bool:
    """Return whether a path is a symbolic link or Windows reparse point.

    Path.is_junction() was added in Python 3.12. The st_file_attributes
    fallback also detects junctions when the bridge is imported by an older
    Python runtime. Treat other Windows reparse points as links as well:
    following an unfamiliar reparse point is not safe for workspace isolation.
    """
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        # Fail closed when the filesystem cannot tell us what this path is.
        return True

    if stat.S_ISLNK(metadata.st_mode):
        return True

    if os.name == "nt":
        # FILE_ATTRIBUTE_REPARSE_POINT is 0x0400. Use the numeric constant so
        # this remains available on all supported Python versions.
        if getattr(metadata, "st_file_attributes", 0) & 0x0400:
            return True

        # Prefer the standard-library junction check when it is available.
        is_junction = getattr(path, "is_junction", None)
        if is_junction is not None:
            try:
                return bool(is_junction())
            except OSError:
                return True

    return False


def get_project(project: str) -> Path:
    """Resolve a direct child project and report invalid selections as MCP errors."""

    if not isinstance(project, str) or not project or project in {".", ".."}:
        raise ToolError("Invalid project name. Provide a direct child project folder name.")

    if Path(project).name != project or "/" in project or "\\" in project:
        raise ToolError("Invalid project name. Provide a project folder name, not a path.")

    if not WORKSPACE_ROOT.is_dir():
        raise ToolError(
            "The configured workspace root does not exist. Create it or use "
            "create_project to initialize the default workspace."
        )

    raw_candidate = WORKSPACE_ROOT / project
    if is_link_or_junction(raw_candidate):
        raise ToolError("Project directories cannot be symbolic links or junctions.")

    try:
        candidate = raw_candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ToolError(
            "The selected project does not exist or is no longer available. "
            "Refresh the project list and select an existing project."
        ) from exc
    except OSError as exc:
        raise ToolError("The selected project could not be resolved safely.") from exc

    if not candidate.is_relative_to(WORKSPACE_ROOT):
        raise ToolError("Project is outside the permitted workspace.")

    if candidate.parent != WORKSPACE_ROOT or not candidate.is_dir():
        raise ToolError("Project must be a direct child directory.")

    return candidate


def get_project_roots(project: str | None = None) -> list[tuple[str, Path]]:
    """Return one project or all permitted direct child projects."""

    if project is not None:
        return [(project, get_project(project))]

    roots = []
    if not WORKSPACE_ROOT.is_dir():
        return roots

    for item in sorted(WORKSPACE_ROOT.iterdir(), key=lambda p: p.name.casefold()):
        if item.name.startswith(".") or item.name.lower() in IGNORED_DIRS:
            continue

        if is_link_or_junction(item) or not item.is_dir():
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
        ".netrc",
        ".git-credentials",
        "credentials",
        "credentials.json",
        "secrets.json",
        "auth.json",
        "accesstokens.json",
        "application_default_credentials.json",
    }

    if name in blocked_names or name.endswith(".env"):
        return True

    if name.startswith(".env."):
        return True

    if name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore", ".p8")):
        return True

    if name.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")):
        return True

    # Common credential stores whose filenames are otherwise generic.
    path_parts = tuple(part.casefold() for part in path.parts)
    sensitive_paths = (
        (".aws", "credentials"),
        (".docker", "config.json"),
        (".kube", "config"),
        (".config", "gcloud", "application_default_credentials.json"),
        (".config", "gh", "hosts.yml"),
        (".azure", "accesstokens.json"),
    )
    if any(
        len(path_parts) >= len(suffix)
        and path_parts[-len(suffix):] == suffix
        for suffix in sensitive_paths
    ):
        return True

    return False


def validate_relative_path(relative_path: str, requested: Path) -> None:
    """Reject path forms that can escape or alias files on Windows."""
    if requested.is_absolute() or requested.root or requested.drive:
        raise ValueError("Absolute and drive-relative paths are not permitted.")

    if chr(0) in relative_path:
        raise ValueError("Null bytes are not permitted in paths.")

    if os.name == "nt":
        reserved_names = {
            "CON", "PRN", "AUX", "NUL",
            *(f"COM{number}" for number in range(1, 10)),
            *(f"LPT{number}" for number in range(1, 10)),
        }
        for part in requested.parts:
            # A colon introduces an NTFS alternate data stream. It can also
            # disguise the default stream of an otherwise blocked secret file.
            if ":" in part:
                raise ValueError("Windows alternate data stream paths are blocked.")

            device_name = part.split(".", 1)[0].strip(" .").upper()
            if device_name in reserved_names:
                raise ValueError("Windows device paths are not permitted.")


def resolve_inside(base: Path, relative_path: str) -> Path:
    """Resolve an existing path while rejecting traversal and links."""

    raw_path = relative_path or "."
    requested = Path(raw_path)
    validate_relative_path(raw_path, requested)

    if ".." in requested.parts:
        raise ValueError("Parent-directory traversal is not permitted.")

    current = base

    for part in requested.parts:
        if part == ".":
            continue

        if is_ignored_directory(part):
            raise ValueError("Access to this directory is excluded.")

        current = current / part

        if is_link_or_junction(current):
            raise ValueError("Access through symbolic links and junctions is blocked.")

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

    if not relative_path:
        raise ValueError("Provide a relative path.")

    validate_relative_path(relative_path, requested)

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

        if is_link_or_junction(current):
            raise ToolError("Writing through symbolic links and junctions is blocked.")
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

    if is_link_or_junction(target):
        raise ValueError("Writing through symbolic links and junctions is blocked.")

    if not target.resolve(strict=False).is_relative_to(base):
        raise ValueError("Target escapes the permitted project.")

    if is_sensitive_file(target):
        raise ValueError("Writing to credential-sensitive files is blocked.")

    return target


def iter_project_files(
    project_root: Path,
    on_error=None,
):
    """Yield permitted files using an explicit, no-follow directory walk.

    Do not rely on os.walk(followlinks=False) for Windows junctions: junctions
    are reparse points, not ordinary symbolic links, and their treatment by
    directory walkers differs across Python/Windows versions. Inspect each
    entry before deciding whether it may be added to the traversal stack.
    """
    pending = [project_root]

    while pending:
        current_path = pending.pop()

        # A directory can be replaced with a junction after it was queued.
        # Recheck immediately before scanning it.
        if is_link_or_junction(current_path):
            continue

        try:
            with os.scandir(current_path) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.name.casefold())
        except OSError as exc:
            if on_error is not None:
                on_error(exc)
            continue

        child_directories = []

        for entry in entries:
            if is_ignored_directory(entry.name):
                continue

            entry_path = Path(entry.path)

            # Check the reparse-point bit before asking whether the entry is a
            # directory or file. Those queries can follow Windows junctions.
            if is_link_or_junction(entry_path):
                continue

            try:
                if entry.is_dir(follow_symlinks=False):
                    child_directories.append(entry_path)
                    continue

                if not entry.is_file(follow_symlinks=False):
                    continue
            except OSError as exc:
                if on_error is not None:
                    on_error(exc)
                continue

            if is_sensitive_file(entry_path):
                continue

            yield entry_path

        # Preserve deterministic depth-first traversal order.
        pending.extend(reversed(child_directories))


def validate_result_limit(max_results: int) -> None:
    if not 1 <= max_results <= MAX_SEARCH_RESULTS:
        raise ValueError(
            f"max_results must be between 1 and {MAX_SEARCH_RESULTS}."
        )


# ---------------------------------------------------------------------------
# Existing tools
# ---------------------------------------------------------------------------

def validate_project_name(name: str) -> str:
    """Validate a portable, single-component project directory name."""
    if not isinstance(name, str) or not name or name != name.strip():
        raise ValueError("Project name cannot be empty or have surrounding whitespace.")
    if name in {".", ".."} or name.startswith("."):
        raise ValueError("Project name cannot be a dot path or hidden directory.")
    if len(name) > 100:
        raise ValueError("Project name must be 100 characters or fewer.")
    invalid_characters = '<>:"/\\|?*'
    if any(ord(character) < 32 or character in invalid_characters for character in name):
        raise ValueError("Project name contains characters that are not valid in Windows folder names.")
    if name.endswith((".", " ")):
        raise ValueError("Project name cannot end with a dot or space.")
    device_name = name.split(".", 1)[0].upper()
    reserved_names = {"CON", "PRN", "AUX", "NUL"}
    reserved_names.update(f"COM{number}" for number in range(1, 10))
    reserved_names.update(f"LPT{number}" for number in range(1, 10))
    if device_name in reserved_names:
        raise ValueError("Project name is a reserved Windows device name.")
    return name


@server.tool(
    title="Create project",
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
def create_project(name: str) -> dict[str, str]:
    """Create a new project directory directly inside the configured workspace root."""
    name = validate_project_name(name)
    target = WORKSPACE_ROOT / name

    if is_link_or_junction(target):
        raise ValueError("Project directories cannot be symbolic links or junctions.")
    if target.exists():
        raise FileExistsError("A project with that name already exists.")

    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    target.mkdir()

    # Verify the resulting directory remains a direct child of the configured
    # workspace. Do not follow a reparse point if the directory changed during
    # creation.
    if is_link_or_junction(target):
        raise ValueError("The new project directory was replaced by a link or junction.")
    created = target.resolve(strict=True)
    if created.parent != WORKSPACE_ROOT or not created.is_dir():
        raise ValueError("The new project directory is outside the permitted workspace.")

    return {
        "status": "created",
        "name": name,
        "path": str(created),
    }


@server.tool(
    title="List projects",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
def list_projects() -> list[dict[str, str]]:
    """List project directories directly inside Documents/Coding."""

    return [
        {"name": name, "path": str(path)}
        for name, path in get_project_roots()
    ]


@server.tool(
    title="List project files",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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
            and not is_link_or_junction(current_path / directory)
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

            if is_link_or_junction(file_path) or is_sensitive_file(file_path):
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


@server.tool(
    title="Read file",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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


@server.tool(
    title="Create directory",
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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


@server.tool(
    title="Write file",
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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

@server.tool(
    title="Search file names",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
def search_files(
    query: str,
    project: str | None = None,
    max_results: int = 50,
) -> dict:
    """Find files whose names contain a search string.

    Searches all projects by default. Optionally restrict to one project.
    Generated directories, symbolic links, junctions, and sensitive files are skipped.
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


@server.tool(
    title="Search file contents",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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


@server.tool(
    title="Get project tree",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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
                    if not is_link_or_junction(child)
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


@server.tool(
    title="Get file metadata",
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
@user_facing_errors
@activity_logged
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

register_git_tools(server, get_project, resolve_inside, is_sensitive_file)


# Explicit local Git workflows, GitHub pull requests, and end-of-task verification.
from git_workflow_tools import register_git_workflow_tools

register_git_workflow_tools(server, get_project)


# Read-only integration with the companion VS Code extension.
from vscode_diagnostics import register_vscode_diagnostics_tools

register_vscode_diagnostics_tools(server, get_project)


# Bidirectional editor control through the companion VS Code extension.
from vscode_editor import register_vscode_editor_tools

register_vscode_editor_tools(
    server, get_project, resolve_inside, resolve_write_target, is_sensitive_file
)


# Optional forwarding to the Godot MCP server configured per project.
from godot_proxy import register_godot_proxy_tools

register_godot_proxy_tools(server, get_project, resolve_inside)


if __name__ == "__main__":
    server.run(transport="stdio")
