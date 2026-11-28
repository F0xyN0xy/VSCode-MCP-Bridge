"""Non-secret application configuration and validation."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

TUNNEL_ID_PATTERN = re.compile(
    r"^tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}$"
)
APP_DIRECTORY_NAME = "VSCodeMCPBridge"
CONFIG_FILENAME = "config.json"


@dataclass(frozen=True)
class AppConfig:
    tunnel_id: str
    workspace_root: str
    server_path: str
    python_executable: str
    tunnel_client_path: str
    profile_name: str = "local-stdio"
    start_with_windows: bool = False

    def validate(self, *, require_files: bool = True) -> None:
        if not TUNNEL_ID_PATTERN.fullmatch(self.tunnel_id.strip()):
            raise ValueError(
                "Tunnel ID format is invalid. Copy the complete ID from "
                "the OpenAI Tunnels page."
            )

        for label, raw_path in (
            ("Workspace folder", self.workspace_root),
            ("MCP server", self.server_path),
            ("Python executable", self.python_executable),
            ("Tunnel client", self.tunnel_client_path),
        ):
            if not raw_path.strip():
                raise ValueError(f"{label} path is required.")
            path = Path(raw_path).expanduser()
            if not path.is_absolute():
                raise ValueError(f"{label} path must be absolute.")
            if require_files:
                expected_directory = label == "Workspace folder"
                if expected_directory and not path.is_dir():
                    raise ValueError(f"{label} does not exist or is not a directory.")
                if not expected_directory and not path.is_file():
                    raise ValueError(f"{label} does not exist or is not a file.")

        if Path(self.server_path).name.lower() != "server.py":
            raise ValueError("MCP server path must point to server.py.")

        if not self.profile_name or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", self.profile_name
        ):
            raise ValueError("Profile name contains unsupported characters.")


def get_config_directory() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_DIRECTORY_NAME
    return Path.home() / ".config" / APP_DIRECTORY_NAME


def get_config_path() -> Path:
    return get_config_directory() / CONFIG_FILENAME


def save_config(config: AppConfig, path: Path | None = None) -> Path:
    config.validate()
    destination = path or get_config_path()
    destination.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(asdict(config), indent=2) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=".config-",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary.write(payload)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, destination)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink(missing_ok=True)

    return destination


def load_config(path: Path | None = None) -> AppConfig | None:
    source = path or get_config_path()
    if not source.exists():
        return None

    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
        config = AppConfig(**payload)
    except (OSError, json.JSONDecodeError, TypeError) as exc:
        raise ValueError("The saved bridge configuration is invalid.") from exc

    config.validate()
    return config
