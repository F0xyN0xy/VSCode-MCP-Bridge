"""Desktop entry point with a readable agent-activity timeline."""

from __future__ import annotations

import json
import re
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from bridge_manager.modern_ui import ModernSetupWizard
from bridge_manager.wizard import SetupWizard


_SECRET_PATTERNS = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_ -]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\bsk-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_KEY]"),
)


class DesktopManager(ModernSetupWizard):
    def __init__(self, root: tk.Tk) -> None:
        self._activity_mode = "agent"
        self._last_log_lines: list[str] = []
        super().__init__(root)

    def _build_setup(self) -> None:
        SetupWizard._build_setup(self)
        first_content = self.setup_tab.winfo_children()[0]
        ttk.Label(
            self.setup_tab, text="Configuration", style="PageTitle.TLabel"
        ).pack(anchor="w", before=first_content)
        ttk.Label(
            self.setup_tab,
            text="Manage tunnel credentials, the workspace boundary and local runtime components.",
            style="Muted.TLabel", wraplength=760,
        ).pack(anchor="w", pady=(4, 18), before=first_content)

    @staticmethod
    def _redact(value: str) -> str:
        for pattern, replacement in _SECRET_PATTERNS:
            value = pattern.sub(replacement, value)
        return value

    def _read_agent_activity(self, limit: int = 250) -> list[str]:
        path = self._app_directory() / "logs" / "agent-activity.jsonl"
        try:
            if not path.is_file():
                return [
                    "No agent tool activity has been recorded yet.",
                    "Start or reconnect the tunnel, then use an MCP tool from your agent.",
                ]
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                raw_lines = handle.readlines()[-limit:]
        except OSError as exc:
            return [f"Could not read agent activity history: {type(exc).__name__}: {exc}"]

        rendered: list[str] = []
        for raw in raw_lines:
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                rendered.append("[warning] An invalid activity record was skipped.")
                continue
            if not isinstance(event, dict):
                rendered.append("[warning] An invalid activity record was skipped.")
                continue

            timestamp = str(event.get("timestamp", ""))
            clock = timestamp[11:19] if len(timestamp) >= 19 else "--:--:--"
            outcome = event.get("outcome", "info")
            if event.get("kind") == "tool":
                tool = str(event.get("tool", "unknown tool"))
                arguments = event.get("arguments", {})
                result = event.get("result", {})
                context = " · ".join(
                    f"{key}={value}" for key, value in arguments.items()
                ) if isinstance(arguments, dict) else ""

                # Avoid repeating identifiers already shown as call arguments.
                result_summary = ""
                if outcome == "success" and isinstance(result, dict):
                    argument_values = list(arguments.values()) if isinstance(arguments, dict) else []
                    useful_result = {
                        key: value for key, value in result.items()
                        if not any(value == argument_value for argument_value in argument_values)
                    }
                    result_summary = " · ".join(
                        f"{key}={value}" for key, value in useful_result.items()
                    )

                duration = event.get("duration_ms")
                if outcome == "success":
                    line = f"{clock}  TOOL  {tool}"
                    if context:
                        line += f"  · {context}"
                    line += "  · ✓ completed"
                    if result_summary:
                        line += f"  · {result_summary}"
                else:
                    line = f"{clock}  TOOL  {tool}"
                    if context:
                        line += f"  · {context}"
                    line += (
                        f"  · ✕ failed ({event.get('error_type', 'Error')}: "
                        f"{event.get('error', 'Unknown error')})"
                    )
                if duration is not None:
                    line += f"  · {duration} ms"
            else:
                action = str(event.get("action", "Manager event"))
                detail = str(event.get("detail", "")).strip()
                symbol = "✕" if outcome == "error" else "✓" if outcome == "success" else "•"
                line = f"{clock}  MANAGER  {symbol} {action}"
                if detail:
                    line += f"  · {detail}"
            rendered.append(self._redact(line))

        if not rendered:
            return ["No agent activity has been recorded yet."]
        return rendered

    def _toggle_activity_mode(self) -> None:
        self._activity_mode = "tunnel" if self._activity_mode == "agent" else "agent"
        if hasattr(self, "activity_mode_button"):
            self.activity_mode_button.configure(
                text="Show agent activity" if self._activity_mode == "tunnel" else "Show tunnel output"
            )
        self._last_log_lines = []
        self._refresh_status()

    def _refresh_log_view(self, lines: list[str]) -> None:
        """Incrementally append new timeline rows without repainting the full widget."""
        if not hasattr(self, "log_view"):
            return
        new_lines = (
            list(lines) if self._activity_mode == "tunnel"
            else self._read_agent_activity()
        )
        old_lines = getattr(self, "_last_log_lines", [])
        if new_lines == old_lines:
            return

        try:
            view = self.log_view.yview()
            was_at_bottom = not view or view[1] >= 0.999
        except tk.TclError:
            was_at_bottom = True

        self.log_view.configure(state="normal")
        append_lines: list[str]
        remove_count = 0

        if old_lines and new_lines[:len(old_lines)] == old_lines:
            append_lines = new_lines[len(old_lines):]
        else:
            overlap = 0
            maximum = min(len(old_lines), len(new_lines))
            for size in range(maximum, 0, -1):
                if old_lines[-size:] == new_lines[:size]:
                    overlap = size
                    break
            if overlap:
                append_lines = new_lines[overlap:]
                remove_count = max(0, len(old_lines) + len(append_lines) - len(new_lines))
            else:
                self.log_view.delete("1.0", "end")
                append_lines = new_lines
                old_lines = []

        if remove_count:
            self.log_view.delete("1.0", f"{remove_count + 1}.0")

        for line in append_lines:
            lower = line.lower()
            tag = (
                "error" if any(word in lower for word in ("error", "failed", "unauthorized", "panic", "traceback", "✕"))
                else "success" if any(word in lower for word in ("completed", "connected", "started", "✓"))
                else "warning" if "warning" in lower
                else "muted" if "debug" in lower
                else None
            )
            if tag:
                self.log_view.insert("end", line + "\n", tag)
            else:
                self.log_view.insert("end", line + "\n")
        self.log_view.configure(state="disabled")
        self._last_log_lines = new_lines
        self._last_log_size = sum(len(line) for line in new_lines)
        if was_at_bottom or not old_lines:
            self.log_view.see("end")


def main() -> None:
    root = tk.Tk()
    DesktopManager(root)
    root.mainloop()


if __name__ == "__main__":
    main()
