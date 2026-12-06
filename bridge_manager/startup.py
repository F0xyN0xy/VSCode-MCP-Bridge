"""Per-user Windows startup registration for the bridge manager."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "VSCodeMCPBridge"


def startup_command(project_root: Path) -> str:
    """Build the command Windows runs at user logon."""
    import sys

    if getattr(sys, "frozen", False):
        return subprocess.list2cmdline([sys.executable])

    python_executable = Path(sys.executable)
    if python_executable.name.lower() == "python.exe":
        pythonw = python_executable.with_name("pythonw.exe")
        executable = str(pythonw) if pythonw.is_file() else sys.executable
    else:
        executable = sys.executable

    code = (
        "import os,sys; "
        f"root={str(project_root.resolve())!r}; "
        "os.chdir(root); sys.path.insert(0,root); "
        "from bridge_manager.desktop import main; main()"
    )
    return subprocess.list2cmdline([executable, "-c", code])


def set_startup_enabled(project_root: Path, enabled: bool) -> None:
    """Enable or disable startup for the current Windows user (no admin rights)."""
    if os.name != "nt":
        raise RuntimeError("Windows startup registration is available only on Windows.")

    import winreg

    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        if enabled:
            winreg.SetValueEx(
                key, RUN_VALUE, 0, winreg.REG_SZ, startup_command(project_root)
            )
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def is_startup_enabled() -> bool:
    if os.name != "nt":
        return False

    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE
        ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE)
            return bool(value)
    except FileNotFoundError:
        return False
