"""Translate expected user-input and filesystem failures into MCP tool errors."""

from functools import wraps

from mcp.server.mcpserver.exceptions import ToolError


def user_facing_errors(function):
    """Keep expected validation/filesystem failures out of MCP tracebacks."""

    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except ToolError:
            raise
        except ValueError as exc:
            raise ToolError(
                str(exc) or "The supplied value is invalid."
            ) from exc
        except FileExistsError as exc:
            raise ToolError(
                str(exc) or "A file or directory with that name already exists."
            ) from exc
        except FileNotFoundError as exc:
            raise ToolError(
                "The requested file or directory no longer exists."
            ) from exc
        except PermissionError as exc:
            raise ToolError(
                "Permission was denied while accessing the requested path."
            ) from exc
        except OSError as exc:
            raise ToolError(
                "The filesystem operation could not be completed. "
                "Check the path and permissions."
            ) from exc

    return wrapped
