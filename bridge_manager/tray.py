"""Optional Windows notification-area icon."""

from __future__ import annotations

from pathlib import Path
from typing import Callable


class TrayController:
    """Small pystray adapter; callbacks are dispatched by the UI."""

    def __init__(
        self,
        icon_path: Path,
        on_show: Callable[[], None],
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        on_exit: Callable[[], None],
    ) -> None:
        try:
            import pystray
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError(
                "System-tray support is unavailable. Install the manager requirements."
            ) from exc

        image = Image.open(icon_path).convert("RGBA")
        menu = pystray.Menu(
            pystray.MenuItem("Open manager", lambda _icon, _item: on_show()),
            pystray.MenuItem("Start tunnel", lambda _icon, _item: on_start()),
            pystray.MenuItem("Stop tunnel", lambda _icon, _item: on_stop()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", lambda _icon, _item: on_exit()),
        )
        self._icon = pystray.Icon(
            "VSCodeMCPBridge", image, "VS Code MCP Bridge", menu=menu
        )

    def start(self) -> None:
        self._icon.run_detached()

    def stop(self) -> None:
        self._icon.stop()
