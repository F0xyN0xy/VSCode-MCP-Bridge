"""Safe proxy for a project's configured Godot MCP stdio server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from mcp import Client, StdioServerParameters
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations


def _load_godot_parameters(
    project: str,
    get_project: Callable[[str], Path],
    resolve_inside: Callable[[Path, str], Path],
) -> StdioServerParameters:
    """Load and validate the Godot server entry from the selected project."""
    project_root = get_project(project)
    config_path = resolve_inside(project_root, ".vscode/mcp.json")

    try:
        payload = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ToolError("Could not read the project's .vscode/mcp.json.") from exc

    if not isinstance(payload, dict):
        raise ToolError("The project's MCP configuration must be a JSON object.")

    servers = payload.get("servers")
    entry = servers.get("godot") if isinstance(servers, dict) else None
    if not isinstance(entry, dict):
        raise ToolError(
            "No 'servers.godot' entry was found in the project's .vscode/mcp.json."
        )

    command = entry.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ToolError("The Godot MCP command is missing from .vscode/mcp.json.")

    if entry.get("type", "stdio") != "stdio":
        raise ToolError("The configured Godot MCP server must use STDIO transport.")

    command_path = Path(command).expanduser()
    if command_path.name.casefold() not in {"godot-mcp.exe", "godot-mcp"}:
        raise ToolError("The configured command must be the Godot MCP executable.")
    if not command_path.is_absolute() or not command_path.is_file():
        raise ToolError(
            "The Godot MCP command must be an absolute path to an existing executable."
        )

    args = entry.get("args", [])
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        raise ToolError("The Godot MCP args value must be an array of strings.")

    raw_env = entry.get("env", {})
    if not isinstance(raw_env, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in raw_env.items()
    ):
        raise ToolError("The Godot MCP env value must contain string key/value pairs.")

    # Only pass the Godot executable path through this proxy. In particular,
    # do not forward arbitrary environment variables or credentials.
    unexpected_env = set(raw_env) - {"GODOT_PATH"}
    if unexpected_env:
        raise ToolError(
            "The Godot MCP proxy only permits the GODOT_PATH environment variable. "
            f"Remove unsupported entries: {', '.join(sorted(unexpected_env))}."
        )

    env = dict(raw_env)
    godot_path = env.get("GODOT_PATH")
    if not godot_path:
        raise ToolError("GODOT_PATH is missing from the Godot MCP env configuration.")

    godot_executable = Path(godot_path).expanduser()
    if "godot" not in godot_executable.name.casefold():
        raise ToolError("GODOT_PATH must point to a Godot executable.")
    if not godot_executable.is_absolute() or not godot_executable.is_file():
        raise ToolError("GODOT_PATH must point to an existing absolute Godot executable.")

    raw_cwd = entry.get("cwd", "${workspaceFolder}")
    if raw_cwd not in (None, "", "${workspaceFolder}"):
        requested_cwd = Path(raw_cwd).expanduser()
        if requested_cwd.is_absolute():
            try:
                resolved_cwd = requested_cwd.resolve(strict=True)
            except OSError as exc:
                raise ToolError("The configured Godot MCP working directory is unavailable.") from exc
        else:
            try:
                resolved_cwd = resolve_inside(project_root, str(requested_cwd))
            except (OSError, ValueError) as exc:
                raise ToolError("The configured Godot MCP working directory is invalid.") from exc
        if resolved_cwd != project_root.resolve(strict=True):
            raise ToolError(
                "For safety, the Godot MCP working directory must be the project root."
            )

    return StdioServerParameters(
        command=str(command_path.resolve(strict=True)),
        args=args,
        env=env,
        cwd=str(project_root),
    )


async def _discover_godot_tools(parameters: StdioServerParameters) -> list[dict[str, Any]]:
    try:
        async with Client(server=parameters) as client:
            response = await client.list_tools()
            return [
                tool.model_dump(mode="json", by_alias=True, exclude_none=True)
                for tool in response.tools
            ]
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(
            "Could not connect to the configured Godot MCP server. "
            "Check that Godot is open, the Godot MCP Bridge plugin is enabled, "
            "and the executable paths in .vscode/mcp.json are correct. "
            f"Underlying error: {type(exc).__name__}: {exc}"
        ) from exc


async def _forward_godot_tool(
    parameters: StdioServerParameters,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    try:
        async with Client(server=parameters) as client:
            listing = await client.list_tools()
            available = {tool.name for tool in listing.tools}
            if tool_name not in available:
                raise ToolError(
                    f"Godot MCP tool '{tool_name}' is not available. "
                    "Call godot_list_tools to see the current tool list."
                )
            result = await client.call_tool(tool_name, arguments)
            return result.model_dump(mode="json", by_alias=True, exclude_none=True)
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(
            f"Godot MCP tool '{tool_name}' failed: {type(exc).__name__}: {exc}"
        ) from exc


def register_godot_proxy_tools(
    server: MCPServer,
    get_project: Callable[[str], Path],
    resolve_inside: Callable[[Path, str], Path],
) -> None:
    """Register project-scoped Godot MCP discovery and forwarding tools."""

    @server.tool(
        name="godot_list_tools",
        title="List Godot tools",
        description=(
            "Discover the tools exposed by the Godot MCP server configured in the "
            "selected project's .vscode/mcp.json. Requires the Godot editor and "
            "Godot MCP Bridge plugin to be running."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def godot_list_tools(project: str) -> dict[str, Any]:
        parameters = _load_godot_parameters(project, get_project, resolve_inside)
        tools = await _discover_godot_tools(parameters)
        return {"project": project, "tool_count": len(tools), "tools": tools}

    @server.tool(
        name="godot_call_tool",
        title="Call Godot tool",
        description=(
            "Call a named tool exposed by the Godot MCP server configured in the "
            "selected project's .vscode/mcp.json. Use godot_list_tools first to "
            "inspect the available tool names and argument schemas. This can modify "
            "the Godot project or live editor state depending on the selected tool."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    )
    async def godot_call_tool(
        project: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ToolError("Provide a non-empty Godot MCP tool name.")
        if arguments is not None and not isinstance(arguments, dict):
            raise ToolError("Godot MCP tool arguments must be a JSON object.")
        parameters = _load_godot_parameters(project, get_project, resolve_inside)
        result = await _forward_godot_tool(parameters, tool_name, arguments or {})
        return {"project": project, "tool_name": tool_name, "result": result}
