"""Windows setup wizard and live tunnel manager UI."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from typing import Callable
from tkinter import filedialog, messagebox, ttk

from bridge_manager import __version__
from activity_log import record_manager_event
from bridge_manager.config import AppConfig, load_config, save_config
from bridge_manager.credentials import has_runtime_key, store_runtime_key
from bridge_manager.runtime import RuntimeManager
from bridge_manager.startup import is_startup_enabled, set_startup_enabled
from bridge_manager.tray import TrayController
from bridge_manager.updates import (
    ReleaseInfo,
    UpdateError,
    check_latest_release,
    download_and_stage_update,
    launch_update_helper,
)

TUNNELS_URL = "https://platform.openai.com/settings/organization/tunnels"
RUNTIME_KEYS_URL = "https://platform.openai.com/settings/organization/api-keys"
TUNNEL_DOWNLOAD_URL = "https://github.com/openai/tunnel-client/releases/latest"
GITHUB_NEW_ISSUE_URL = "https://github.com/F0xyN0xy/VSCode-MCP-Bridge/issues/new"


def sanitize_report_text(value: str) -> str:
    """Remove common credential formats before placing logs in an issue draft."""
    value = re.sub(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+", r"\1[REDACTED]", value)
    value = re.sub(r"(?i)((?:api[_ -]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+", r"\1[REDACTED]", value)
    value = re.sub(r"(?i)\bsk-[A-Za-z0-9_-]{12,}\b", "[REDACTED_KEY]", value)
    value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", value)
    return value


def _find_bundled_components(root: Path) -> tuple[Path, Path, Path] | None:
    """Return packaged server, Python runtime and tunnel-client when all exist."""
    server = root / "server" / "server.py"
    python = root / "runtime" / "python.exe"
    tunnel = root / "tunnel-client.exe"
    cloudflared = root / "cloudflared.exe"
    server_dependencies = (
        "activity_log.py",
        "tool_errors.py",
        "git_tools.py",
        "git_workflow_tools.py",
        "vscode_diagnostics.py",
    )
    if (
        all(path.is_file() for path in (server, python, tunnel, cloudflared))
        and all((server.parent / name).is_file() for name in server_dependencies)
    ):
        return server, python, tunnel
    return None


class SetupWizard:
    """Dark dashboard, setup form, live log and process diagnostics."""

    BG = "#171A23"
    PANEL = "#202633"
    PANEL_ALT = "#252D3A"
    TEXT = "#E0E5EF"
    MUTED = "#A6B0C1"
    ACCENT = "#8178D0"
    BLUE = "#55B8F2"
    GREEN = "#42C99A"
    YELLOW = "#F0BD63"
    RED = "#F07885"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("VS Code MCP Bridge")
        root.geometry("980x820")
        root.minsize(820, 700)
        root.configure(background=self.BG)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.project_root = self._distribution_root()
        os.environ["MCP_ACTIVITY_LOG"] = str(
            self._app_directory() / "logs" / "agent-activity.jsonl"
        )
        self.runtime: RuntimeManager | None = None
        self.tray: TrayController | None = None
        self._closing = False
        self._tray_error: str | None = None
        self._tray_error_notified = False
        self._doctor_running = False
        self._start_pending = False
        self._stop_pending = False
        self._restart_pending = False
        self._update_running = False
        self._pending_update: tuple[ReleaseInfo, Path] | None = None
        self._last_log_size = -1
        self._control_plane_state = "Starting…"

        self.tunnel_id = tk.StringVar()
        self.runtime_key = tk.StringVar()
        self.workspace_root = tk.StringVar(value=str(self._default_workspace_path()))
        bundled_components = _find_bundled_components(self.project_root)
        self._bundled_components = bundled_components is not None
        bundled_server = self.project_root / "server" / "server.py"
        default_server = bundled_server if bundled_server.is_file() else self.project_root / "server.py"
        self.server_path = tk.StringVar(value=str(default_server))
        self.python_path = tk.StringVar(value=self._default_python_path())
        bundled_tunnel = self.project_root / "tunnel-client.exe"
        default_tunnel = (
            bundled_tunnel
            if bundled_tunnel.is_file()
            else self.project_root / "tunnel-client" / "tunnel-client.exe"
        )
        self.tunnel_client_path = tk.StringVar(value=str(default_tunnel))
        self.profile_name = tk.StringVar(value="local-stdio")
        self.start_with_windows = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Configure your tunnel, then start the connection.")
        self.diag_vars = {
            "process": tk.StringVar(value="Stopped"),
            "control": tk.StringVar(value="Not checked"),
            "mcp": tk.StringVar(value="Not verified"),
            "workspace": tk.StringVar(value="Not verified"),
        }
        self._build_styles()
        self._build()
        self._load_existing()
        self._ensure_tray()
        self._schedule_status_refresh()

    @staticmethod
    def _distribution_root() -> Path:
        """Locate the manager's adjacent distribution, not PyInstaller's temp dir."""
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
        return Path(__file__).resolve().parents[1]

    @staticmethod
    def _default_workspace_path() -> Path:
        candidates = (
            Path.home() / "OneDrive" / "Dokumente" / "Coding",
            Path.home() / "OneDrive" / "Documents" / "Coding",
            Path.home() / "Dokumente" / "Coding",
            Path.home() / "Documents" / "Coding",
        )
        return next((path for path in candidates if path.is_dir()), candidates[-1])

    def _default_python_path(self) -> str:
        bundled = self.project_root / "runtime" / "python.exe"
        if bundled.is_file():
            return str(bundled)
        if getattr(sys, "frozen", False):
            return shutil.which("python") or shutil.which("py") or ""
        return sys.executable

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=self.BG)
        style.configure("Panel.TFrame", background=self.PANEL)
        style.configure("Alt.TFrame", background=self.PANEL_ALT)
        style.configure("TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=self.BG, foreground=self.MUTED)
        style.configure("Title.TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 23, "bold"))
        style.configure("Subtitle.TLabel", background=self.BG, foreground=self.MUTED, font=("Segoe UI", 10))
        style.configure("CardTitle.TLabel", background=self.PANEL, foreground=self.MUTED, font=("Segoe UI", 9, "bold"))
        style.configure("CardValue.TLabel", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 15, "bold"))
        style.configure("TNotebook", background=self.BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=self.PANEL_ALT, foreground=self.MUTED, padding=(18, 9), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", "#3A3850")], foreground=[("selected", self.TEXT)])
        style.configure("TButton", background=self.PANEL_ALT, foreground=self.TEXT, padding=(12, 8), borderwidth=0, font=("Segoe UI", 9, "bold"))
        style.map("TButton", background=[("active", "#394354"), ("disabled", self.PANEL)])
        style.configure("Accent.TButton", background=self.ACCENT, foreground=self.TEXT)
        style.map("Accent.TButton", background=[("active", "#7168BC")])
        style.configure("TEntry", fieldbackground="#171D28", foreground=self.TEXT, insertcolor=self.TEXT, padding=7)
        style.configure("TCheckbutton", background=self.PANEL, foreground=self.TEXT)
        style.map("TCheckbutton", background=[("active", self.PANEL)])
        style.configure("TLabelframe", background=self.PANEL, foreground=self.TEXT, bordercolor="#3A4353")
        style.configure("TLabelframe.Label", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 10, "bold"))

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=22)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 17))
        title_area = ttk.Frame(header)
        title_area.pack(side="left", fill="x", expand=True)
        ttk.Label(title_area, text="VS CODE MCP BRIDGE", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title_area, text="Local workspace connector  /  Windows manager", style="Subtitle.TLabel").pack(anchor="w", pady=(3, 0))
        self.header_status = tk.Label(header, text="● OFFLINE", bg=self.BG, fg=self.MUTED, font=("Segoe UI", 10, "bold"))
        self.header_status.pack(side="right", padx=(10, 0), pady=8)

        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.dashboard = ttk.Frame(self.tabs, padding=14)
        self.setup_tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(self.dashboard, text="  Overview  ")
        self.tabs.add(self.setup_tab, text="  Setup & credentials  ")
        self._build_dashboard()
        self._build_setup()

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Label(footer, textvariable=self.status, style="Muted.TLabel", wraplength=680).pack(side="left", fill="x", expand=True)
        ttk.Button(footer, text="Save configuration", command=self._save).pack(side="right")

    def _build_dashboard(self) -> None:
        intro = ttk.Frame(self.dashboard)
        intro.pack(fill="x", pady=(0, 12))
        ttk.Label(intro, text="Connection overview", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(intro, text="Process state is not the same as a verified MCP connection. Each check is reported separately.", style="Muted.TLabel", wraplength=850).pack(anchor="w", pady=(3, 0))

        cards = ttk.Frame(self.dashboard)
        cards.pack(fill="x", pady=(0, 14))
        for column, (key, label) in enumerate((("process", "TUNNEL PROCESS"), ("control", "CONTROL PLANE"), ("mcp", "MCP SERVER"), ("workspace", "WORKSPACE"))):
            card = ttk.Frame(cards, style="Panel.TFrame", padding=14)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 7, 0))
            ttk.Label(card, text=label, style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=self.diag_vars[key], style="CardValue.TLabel").pack(anchor="w", pady=(9, 0))
            cards.columnconfigure(column, weight=1, uniform="cards")

        actions = ttk.Frame(self.dashboard)
        actions.pack(fill="x", pady=(0, 14))
        self.start_button = ttk.Button(actions, text="▶  Start tunnel", style="Accent.TButton", command=self._start_runtime)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(actions, text="■  Stop tunnel", command=self._stop_runtime, state="disabled")
        self.stop_button.pack(side="left", padx=(0, 8))
        self.restart_button = ttk.Button(actions, text="↻  Restart MCP server", command=self._restart_runtime, state="disabled")
        self.restart_button.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Run diagnostics", command=self._save_and_test).pack(side="left")

        utility_actions = ttk.Frame(self.dashboard)
        utility_actions.pack(fill="x", pady=(0, 14))
        ttk.Button(utility_actions, text="Open log file", command=self._open_log).pack(side="left", padx=(0, 8))
        ttk.Button(utility_actions, text="Copy log", command=self._copy_log).pack(side="left", padx=(0, 8))
        self.update_button = ttk.Button(utility_actions, text="Check for updates", command=self._check_for_updates)
        self.update_button.pack(side="left", padx=(0, 8))
        self.report_button = ttk.Button(utility_actions, text="Report issue on GitHub", command=self._report_issue, state="disabled")
        self.report_button.pack(side="left")

        log_panel = ttk.Frame(self.dashboard, style="Panel.TFrame", padding=12)
        log_panel.pack(fill="both", expand=True)
        log_header = ttk.Frame(log_panel, style="Panel.TFrame")
        log_header.pack(fill="x", pady=(0, 8))
        ttk.Label(log_header, text="LIVE ACTIVITY", style="CardTitle.TLabel").pack(side="left")
        ttk.Label(log_header, text="Auto-refresh · latest 250 lines", background=self.PANEL, foreground=self.MUTED).pack(side="right")
        text_frame = ttk.Frame(log_panel, style="Panel.TFrame")
        text_frame.pack(fill="both", expand=True)
        self.log_view = tk.Text(text_frame, height=18, bg="#171D28", fg="#CBD3E0", insertbackground=self.TEXT, relief="flat", wrap="word", font=("Cascadia Mono", 9), padx=10, pady=10, state="disabled")
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=self.log_view.yview)
        self.log_view.configure(yscrollcommand=scrollbar.set)
        self.log_view.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.log_view.tag_configure("error", foreground=self.RED)
        self.log_view.tag_configure("success", foreground=self.GREEN)
        self.log_view.tag_configure("warning", foreground=self.YELLOW)
        self.log_view.tag_configure("muted", foreground=self.MUTED)
        self.log_view.bind("<Control-c>", self._copy_selected_log)
        self.log_view.bind("<Control-C>", self._copy_selected_log)
        self.log_view.bind("<Control-a>", self._select_all_log)
        self.log_view.bind("<Control-A>", self._select_all_log)
        self.log_menu = tk.Menu(self.log_view, tearoff=False)
        self.log_menu.add_command(label="Copy", command=self._copy_selected_log)
        self.log_menu.add_command(label="Copy all", command=self._copy_log)
        self.log_view.bind("<Button-3>", self._show_log_menu)

    def _build_setup(self) -> None:
        account = ttk.LabelFrame(self.setup_tab, text="OpenAI tunnel credentials", padding=12)
        account.pack(fill="x", pady=(0, 12))
        ttk.Label(account, text="Use a restricted Runtime API key with Tunnels Read and Tunnels Use permissions.", background=self.PANEL, foreground=self.MUTED, wraplength=820).pack(anchor="w")
        links = ttk.Frame(account, style="Panel.TFrame")
        links.pack(anchor="w", pady=(9, 8))
        for label, url in (("Open Tunnels page", TUNNELS_URL), ("Open Runtime API keys", RUNTIME_KEYS_URL)):
            ttk.Button(links, text=label, command=lambda target=url: webbrowser.open(target)).pack(side="left", padx=(0, 7))
        if not self._bundled_components:
            ttk.Button(links, text="Download tunnel-client", command=lambda: webbrowser.open(TUNNEL_DOWNLOAD_URL)).pack(side="left", padx=(0, 7))
        self._field(account, "Tunnel ID", self.tunnel_id)
        self._field(account, "Runtime API key", self.runtime_key, show="•")
        ttk.Label(account, text="The key is saved in Windows Credential Manager. It is never written to the profile or config file.", background=self.PANEL, foreground=self.MUTED, wraplength=820).pack(anchor="w", pady=(5, 0))

        paths = ttk.LabelFrame(self.setup_tab, text="Local components", padding=12)
        paths.pack(fill="x", pady=(0, 12))
        self._path_field(paths, "Workspace folder", self.workspace_root, directory=True)
        if self._bundled_components:
            ttk.Label(
                paths,
                text="Python, the MCP server and the official OpenAI tunnel-client were installed with the manager and are selected automatically.",
                background=self.PANEL,
                foreground=self.MUTED,
                wraplength=820,
            ).pack(anchor="w", pady=(6, 8))
        else:
            self._path_field(paths, "MCP server (server.py)", self.server_path)
            self._path_field(paths, "Python executable", self.python_path)
            self._path_field(paths, "Tunnel client executable", self.tunnel_client_path)
        self._field(paths, "Tunnel profile name", self.profile_name)
        ttk.Checkbutton(paths, text="Start manager when I sign in to Windows (current user only)", variable=self.start_with_windows).pack(anchor="w", pady=(8, 0))
        ttk.Label(self.setup_tab, text="Tip: the manager reads the saved key from Credential Manager every time it starts the tunnel. You do not need to paste it again after restarting Windows.", style="Muted.TLabel", wraplength=850).pack(anchor="w", pady=5)

    @staticmethod
    def _field(parent, label: str, variable: tk.StringVar, show: str = "") -> None:
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.pack(fill="x", pady=4)
        ttk.Label(frame, text=label, width=23, background="#202633", foreground="#C4CCDA").pack(side="left")
        ttk.Entry(frame, textvariable=variable, show=show).pack(side="left", fill="x", expand=True)

    def _path_field(self, parent, label: str, variable: tk.StringVar, directory: bool = False) -> None:
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.pack(fill="x", pady=3)
        ttk.Label(frame, text=label, width=23, background=self.PANEL, foreground="#C4CCDA").pack(side="left")
        ttk.Entry(frame, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(frame, text="Browse…", command=lambda: self._browse(variable, directory)).pack(side="left", padx=(7, 0))

    def _browse(self, variable: tk.StringVar, directory: bool) -> None:
        selected = filedialog.askdirectory() if directory else filedialog.askopenfilename(filetypes=[("Applications", "*.exe"), ("Python files", "*.py"), ("All files", "*.*")])
        if selected:
            variable.set(selected)

    def _load_existing(self) -> None:
        try:
            config = load_config(require_files=not self._bundled_components)
        except ValueError as exc:
            messagebox.showwarning("Existing configuration", str(exc))
            config = None
        if config:
            self.tunnel_id.set(config.tunnel_id)
            self.workspace_root.set(config.workspace_root)
            if self._bundled_components:
                self.server_path.set(str(self.project_root / "server" / "server.py"))
                self.python_path.set(str(self.project_root / "runtime" / "python.exe"))
                self.tunnel_client_path.set(str(self.project_root / "tunnel-client.exe"))
            else:
                self.server_path.set(config.server_path)
                self.python_path.set(config.python_executable)
                self.tunnel_client_path.set(config.tunnel_client_path)
            self.profile_name.set(config.profile_name)
            self.start_with_windows.set(config.start_with_windows)
        try:
            if has_runtime_key():
                self.status.set("Runtime key found in Windows Credential Manager.")
        except (OSError, RuntimeError) as exc:
            self.status.set(str(exc))
        if os.name == "nt":
            try:
                self.start_with_windows.set(is_startup_enabled())
            except OSError as exc:
                self.status.set(f"Could not read Windows startup setting: {exc}")

    def _current_config(self) -> AppConfig:
        return AppConfig(tunnel_id=self.tunnel_id.get().strip(), workspace_root=self.workspace_root.get().strip(), server_path=self.server_path.get().strip(), python_executable=self.python_path.get().strip(), tunnel_client_path=self.tunnel_client_path.get().strip(), profile_name=self.profile_name.get().strip(), start_with_windows=self.start_with_windows.get())

    def _save(self) -> AppConfig | None:
        config = self._current_config()
        secret = self.runtime_key.get()
        try:
            config.validate()
            if secret.strip():
                store_runtime_key(secret.strip())
            elif not has_runtime_key():
                raise ValueError("Enter your Runtime API key.")
            save_config(config)
            set_startup_enabled(self.project_root, config.start_with_windows)
        except (OSError, RuntimeError, ValueError) as exc:
            record_manager_event("Configuration save failed", outcome="error", detail=str(exc))
            messagebox.showerror("Setup could not be saved", str(exc))
            return None
        self.runtime_key.set("")
        self.status.set("Configuration saved securely.")
        record_manager_event("Configuration saved", outcome="success")
        return config

    def _runtime_manager(self, config: AppConfig) -> RuntimeManager:
        if self.runtime is None or self.runtime.config != config:
            if self.runtime is not None:
                self.runtime.stop()
            self.runtime = RuntimeManager(config, self._app_directory())
        return self.runtime

    def _save_and_test(self) -> None:
        config = self._save()
        if config is None or self._doctor_running or self._start_pending or self._stop_pending or self._restart_pending:
            return
        self._doctor_running = True
        record_manager_event("Diagnostics started")
        self.status.set("Running local tunnel diagnostics…")
        threading.Thread(target=self._run_doctor, args=(config,), daemon=True).start()

    def _run_doctor(self, config: AppConfig) -> None:
        try:
            result = self._runtime_manager(config).doctor()
            output = (result.stdout or "").strip()[-7000:]
            success = result.returncode == 0
            summary = "Local diagnostics passed." if success else "Local diagnostics reported an issue."
            if output:
                summary += "\n\n" + output
        except Exception as exc:
            summary, success = str(exc), False
        self.root.after(0, lambda: self._finish_doctor(success, summary))

    def _finish_doctor(self, success: bool, message: str) -> None:
        self._doctor_running = False
        record_manager_event("Diagnostics completed", outcome="success" if success else "error", detail="Local tunnel-client diagnostic passed." if success else "Local tunnel-client diagnostic reported an issue.")
        self.status.set("Local diagnostics passed; remote MCP access still needs a live test." if success else "Diagnostics need attention.")
        (messagebox.showinfo if success else messagebox.showwarning)("Connection diagnostics", message)
        self._refresh_status()

    def _start_runtime(self) -> None:
        if self._doctor_running or self._start_pending or self._stop_pending or self._restart_pending:
            return
        config = self._save()
        if config is None:
            return
        self._start_pending = True
        record_manager_event("Tunnel start requested")
        self._control_plane_state = "Starting…"
        self.status.set("Starting tunnel-client…")
        self.start_button.configure(state="disabled")
        threading.Thread(target=self._start_worker, args=(config,), daemon=True).start()

    def _start_worker(self, config: AppConfig) -> None:
        try:
            self._runtime_manager(config).start()
            result = (True, "Tunnel-client process started. Waiting for control-plane and MCP checks…")
        except Exception as exc:
            result = (False, str(exc))
        self.root.after(0, lambda: self._finish_start(*result))

    def _finish_start(self, success: bool, message: str) -> None:
        self._start_pending = False
        record_manager_event("Tunnel started" if success else "Tunnel start failed", outcome="success" if success else "error", detail=message)
        self.status.set(message if success else f"Could not start: {message}")
        self._refresh_status()

    def _stop_runtime(self) -> None:
        if self.runtime is None or self._stop_pending or self._start_pending or self._restart_pending:
            return
        self._stop_pending = True
        record_manager_event("Tunnel stop requested")
        self.status.set("Stopping tunnel-client…")
        threading.Thread(target=self._stop_worker, daemon=True).start()

    def _stop_worker(self) -> None:
        runtime = self.runtime
        if runtime is None:
            result = (False, "No tunnel manager is active.")
        else:
            try:
                runtime.stop()
                result = (True, "Tunnel stopped.")
            except Exception as exc:
                result = (False, str(exc))
        self.root.after(0, lambda: self._finish_stop(*result))

    def _finish_stop(self, success: bool, message: str) -> None:
        self._stop_pending = False
        record_manager_event("Tunnel stopped" if success else "Tunnel stop failed", outcome="success" if success else "error", detail=message)
        self.status.set(message if success else f"Could not stop: {message}")
        self._refresh_status()

    def _restart_runtime(self) -> None:
        if (
            self.runtime is None
            or not self.runtime.is_running
            or self._doctor_running
            or self._start_pending
            or self._stop_pending
            or self._restart_pending
        ):
            return
        config = self._save()
        if config is None:
            return
        self._restart_pending = True
        record_manager_event("Tunnel restart requested")
        self._control_plane_state = "Starting…"
        self.status.set("Restarting the MCP tunnel session…")
        self._refresh_status()
        threading.Thread(
            target=self._restart_worker, args=(config,), daemon=True
        ).start()

    def _restart_worker(self, config: AppConfig) -> None:
        try:
            runtime = self._runtime_manager(config)
            runtime.stop()
            runtime.start()
            result = (
                True,
                "Tunnel session restarted. The tunnel-client should relaunch its managed MCP stdio process; verify the MCP client reconnects.",
            )
        except Exception as exc:
            result = (False, str(exc))
        self.root.after(0, lambda: self._finish_restart(*result))

    def _finish_restart(self, success: bool, message: str) -> None:
        self._restart_pending = False
        record_manager_event("Tunnel restarted" if success else "Tunnel restart failed", outcome="success" if success else "error", detail=message)
        self.status.set(message if success else f"Could not restart MCP session: {message}")
        self._refresh_status()

    def _check_for_updates(self) -> None:
        if self._update_running or self._closing:
            return
        self._update_running = True
        record_manager_event("Update check started")
        self.update_button.configure(state="disabled")
        self.status.set("Checking GitHub for a compatible stable release…")
        threading.Thread(target=self._check_update_worker, daemon=True).start()

    def _check_update_worker(self) -> None:
        try:
            release = check_latest_release(__version__)
            error = None
        except Exception as exc:
            release, error = None, str(exc)
        self.root.after(0, lambda: self._finish_update_check(release, error))

    def _finish_update_check(
        self, release: ReleaseInfo | None, error: str | None
    ) -> None:
        self._update_running = False
        self.update_button.configure(state="normal")
        if error:
            record_manager_event("Update check failed", outcome="error", detail=error)
            self.status.set("Update check failed.")
            messagebox.showwarning("Update check failed", error)
            return
        if release is None:
            record_manager_event("Update check completed", outcome="success", detail="No newer stable release was found.")
            self.status.set(f"VS Code MCP Bridge {__version__} is up to date.")
            messagebox.showinfo(
                "No update available",
                f"You're already using the latest stable version ({__version__}).",
            )
            return
        record_manager_event("Update available", detail=f"Version {release.version}")
        if not getattr(sys, "frozen", False):
            self.status.set(
                f"Version {release.version} is available; source checkouts cannot self-update."
            )
            messagebox.showinfo(
                "Update available",
                f"VS Code MCP Bridge {release.version} is available.\n\n"
                "This source/developer run cannot replace its own files. "
                "Install the update using the packaged release instead.",
            )
            return
        install_now = messagebox.askyesno(
            "Update available",
            f"VS Code MCP Bridge {release.version} is available.\n\n"
            "Download and verify the matching Windows package now?",
        )
        if install_now:
            self._stage_update(release)

    def _stage_update(self, release: ReleaseInfo) -> None:
        if self._update_running or self._closing:
            return
        self._update_running = True
        record_manager_event("Update download started", detail=f"Version {release.version}")
        self.update_button.configure(state="disabled")
        self.status.set(f"Downloading and verifying version {release.version}…")
        threading.Thread(
            target=self._stage_update_worker, args=(release,), daemon=True
        ).start()

    def _stage_update_worker(self, release: ReleaseInfo) -> None:
        try:
            staged = download_and_stage_update(release, self.project_root)
            error = None
        except Exception as exc:
            staged, error = None, str(exc)
        self.root.after(
            0, lambda: self._finish_update_stage(release, staged, error)
        )

    def _finish_update_stage(
        self, release: ReleaseInfo, staged: Path | None, error: str | None
    ) -> None:
        self._update_running = False
        self.update_button.configure(state="normal")
        if error or staged is None:
            record_manager_event("Update staging failed", outcome="error", detail=error or "Staging directory was not created.")
            self.status.set("Update download or verification failed.")
            messagebox.showerror(
                "Update could not be prepared",
                error or "The update staging directory was not created.",
            )
            return
        self._pending_update = (release, staged)
        record_manager_event("Update package staged", outcome="success", detail=f"Version {release.version}; checksum verified.")
        install_now = messagebox.askyesno(
            "Update ready",
            f"Version {release.version} has been downloaded, checksum-verified, "
            "and staged.\n\n"
            "Install it now? The tunnel session and manager will close, then "
            "the updated manager will restart.",
        )
        if not install_now:
            shutil.rmtree(staged.parent, ignore_errors=True)
            self._pending_update = None
            self.status.set("Staged update files were discarded; nothing was installed.")
            return
        try:
            launch_update_helper(
                staged,
                self.project_root,
                self._app_directory(),
                os.getpid(),
            )
        except (OSError, UpdateError) as exc:
            shutil.rmtree(staged.parent, ignore_errors=True)
            self._pending_update = None
            self.status.set("Could not start the update installer.")
            messagebox.showerror("Update could not start", str(exc))
            return
        self.status.set("Installing the update and restarting…")
        self._exit()

    def _read_log_tail(self, limit: int = 250) -> list[str]:
        log_path = (
            self.runtime.log_path
            if self.runtime is not None
            else self._app_directory() / "logs" / "tunnel-client.log"
        )
        try:
            if not log_path.is_file():
                return [f"INFO Waiting for tunnel-client log file: {log_path}"]
            with log_path.open("r", encoding="utf-8", errors="replace") as handle:
                return handle.readlines()[-limit:]
        except OSError as exc:
            return [
                f"ERROR Could not read tunnel-client log: {type(exc).__name__}: {exc}"
            ]

    def _refresh_diagnostics(self, lines: list[str]) -> None:
        running = self.runtime is not None and self.runtime.is_running
        self.diag_vars["process"].set("Running" if running else "Stopped")
        server_name = Path(self.server_path.get().strip()).name or "MCP server"
        if not running:
            self._control_plane_state = "Offline"
            self.diag_vars["control"].set(self._control_plane_state)
            self.diag_vars["mcp"].set(f"{server_name} · stopped")
            self.diag_vars["workspace"].set("Not verified")
            self.header_status.configure(text="● OFFLINE", fg=self.MUTED)
            return

        joined = "".join(lines).lower()
        auth_failure = any(token in joined for token in ("401 unauthorized", "403 forbidden", "authentication failed", "invalid api key"))
        metadata_ok = "tunnel metadata fetched" in joined
        dispatcher_active = "dispatcher forwarded command to mcp server" in joined
        poll_failure = any(token in joined for token in ("poll failed", "polling failed", "did not poll"))
        mcp_failure = any(token in joined for token in ("stdio process exited", "mcp command failed", "moduleNotFoundError", "traceback (most recent call last)"))
        mcp_started = any(token in joined for token in ("stdio process started", "mcp server started", "starting stdio"))

        if auth_failure:
            self._control_plane_state = "Auth error"
        elif poll_failure:
            self._control_plane_state = "Poll error"
        elif metadata_ok:
            self._control_plane_state = "Authenticated"
        elif dispatcher_active:
            # A command successfully forwarded to the MCP child proves that
            # the dispatcher/control-plane path is active, even when an older
            # tunnel-client version does not emit a metadata-fetched log line.
            self._control_plane_state = "Connected"
        # Keep the last observed state when its log line moves out of the
        # bounded log tail. A new start/restart resets this state to Starting.
        control = self._control_plane_state
        if mcp_failure:
            mcp = f"{server_name} · failed"
        elif mcp_started:
            mcp = f"{server_name} · started"
        else:
            # The tunnel log does not expose a reliable MCP child-process
            # status on every version. Show the configured server identity
            # instead of the unhelpful and potentially misleading "Unknown".
            mcp = f"{server_name} · configured"

        self.diag_vars["control"].set(control)
        self.diag_vars["mcp"].set(mcp)
        self.diag_vars["workspace"].set("Remote test needed")
        if auth_failure or poll_failure or mcp_failure:
            self.header_status.configure(text="● NEEDS ATTENTION", fg=self.RED)
        elif self._control_plane_state == "Authenticated":
            self.header_status.configure(text="● AUTHENTICATED", fg=self.GREEN)
        elif self._control_plane_state == "Connected":
            self.header_status.configure(text="● CONNECTED", fg=self.GREEN)
        else:
            self.header_status.configure(text="● STARTING", fg=self.YELLOW)

    def _refresh_log_view(self, lines: list[str]) -> None:
        if not hasattr(self, "log_view"):
            return
        content = "".join(lines)
        if len(content) == self._last_log_size:
            return
        self._last_log_size = len(content)
        self.log_view.configure(state="normal")
        self.log_view.delete("1.0", "end")
        for line in lines:
            lower = line.lower()
            tag = "error" if any(word in lower for word in ("error", "failed", "unauthorized", "panic", "traceback")) else "success" if any(word in lower for word in ("metadata fetched", "connected", "started")) else "warning" if "warning" in lower else "muted" if "debug" in lower else None
            if tag is None:
                self.log_view.insert("end", line)
            else:
                self.log_view.insert("end", line, tag)
        self.log_view.configure(state="disabled")
        self.log_view.see("end")

    def _has_recent_activity_errors(self) -> bool:
        activity_path = self._app_directory() / "logs" / "agent-activity.jsonl"
        try:
            with activity_path.open("r", encoding="utf-8", errors="replace") as handle:
                recent = handle.readlines()[-250:]
        except OSError:
            return False
        for line in recent:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("outcome") == "error":
                return True
        return False

    def _refresh_status(self) -> None:
        running = self.runtime is not None and self.runtime.is_running
        busy = self._doctor_running or self._start_pending or self._stop_pending or self._restart_pending or self._update_running
        self.start_button.configure(state="disabled" if running or busy else "normal")
        self.stop_button.configure(state="normal" if running and not busy else "disabled")
        self.restart_button.configure(state="normal" if running and not busy else "disabled")
        self.update_button.configure(state="disabled" if busy else "normal")
        lines = self._read_log_tail()
        self._refresh_diagnostics(lines)
        self._refresh_log_view(lines)
        has_error = (
            (self.runtime is not None and self.runtime.exit_code not in (None, 0))
            or any(any(word in line.lower() for word in ("error", "failed", "unauthorized", "panic", "traceback")) for line in lines)
            or any(variable.get() in ("Auth error", "Poll error", "Failed") for variable in self.diag_vars.values())
            or self._has_recent_activity_errors()
        )
        self.report_button.configure(state="normal" if has_error else "disabled")
        if running:
            self.status.set("Tunnel-client process is running. Check each diagnostic above for actual readiness.")
        elif self.runtime is not None and self.runtime.exit_code is not None:
            self.status.set(f"Tunnel-client exited with code {self.runtime.exit_code}. Check the activity log.")
    def _schedule_status_refresh(self) -> None:
        if not self._closing:
            self._refresh_status()
            self.root.after(1200, self._schedule_status_refresh)

    def _tray_icon_path(self) -> Path | None:
        """Find the icon in source, PyInstaller one-folder, or portable layout."""
        candidates = (
            self.project_root / "assets" / "app.ico",
            self.project_root / "_internal" / "assets" / "app.ico",
        )
        return next((path for path in candidates if path.is_file()), None)

    def _ensure_tray(self) -> None:
        """Initialize tray support once and retain a useful error if it fails."""
        if self.tray is not None:
            return
        icon_path = self._tray_icon_path()
        if icon_path is None:
            self._tray_error = (
                "Notification-area icon was not found. The manager will remain "
                "minimized on the taskbar when its window is closed."
            )
            self.status.set(self._tray_error)
            return
        try:
            tray = TrayController(
                icon_path,
                on_show=lambda: self._dispatch_ui(self._show_window),
                on_start=lambda: self._dispatch_ui(self._start_runtime),
                on_stop=lambda: self._dispatch_ui(self._stop_runtime),
                on_exit=lambda: self._dispatch_ui(self._exit),
            )
            tray.start()
            self.tray = tray
            self._tray_error = None
        except Exception as exc:
            self.tray = None
            self._tray_error = f"Notification-area support could not start: {type(exc).__name__}: {exc}"
            self.status.set(self._tray_error)

    def _start_tray(self) -> None:
        # Backwards-compatible entry point for callers; initialization is
        # deliberately not retried on every dashboard refresh.
        self._ensure_tray()

    def _dispatch_ui(self, callback: Callable[[], None]) -> None:
        self.root.after(0, callback)

    def _show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _on_close(self) -> None:
        if self.tray is not None:
            self.root.withdraw()
            self.status.set("Running in the notification area. Use the tray icon to reopen.")
            return

        # Never terminate the tunnel just because optional tray support failed.
        # Keep the application reachable through its normal taskbar button.
        self.root.iconify()
        if self._tray_error:
            self.status.set(
                f"{self._tray_error} The manager is still running in the taskbar."
            )
            if not self._tray_error_notified:
                self._tray_error_notified = True
                messagebox.showwarning(
                    "Running in the background",
                    f"{self._tray_error}\n\n"
                    "The window has been minimized instead of closed. "
                    "Use its taskbar button to reopen it. Choose Exit from "
                    "the tray menu only when tray support is available.",
                )

    def _copy_selected_log(self, _event=None):
        try:
            selected = self.log_view.get("sel.first", "sel.last")
        except tk.TclError:
            return "break"
        self.root.clipboard_clear()
        self.root.clipboard_append(selected)
        self.status.set("Selected log text copied to clipboard.")
        return "break"

    def _select_all_log(self, _event=None):
        self.log_view.tag_add("sel", "1.0", "end-1c")
        self.log_view.mark_set("insert", "1.0")
        self.log_view.see("insert")
        return "break"

    def _copy_log(self) -> None:
        content = self.log_view.get("1.0", "end-1c")
        if not content:
            self.status.set("There is no log output to copy yet.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        self.status.set("Visible log output copied to clipboard.")

    def _show_log_menu(self, event) -> None:
        try:
            self.log_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.log_menu.grab_release()

    def _report_issue(self) -> None:
        # Prefer the same log source used by the live manager view. If the
        # backing file cannot be read, fall back to the currently displayed
        # text so a report does not silently contain an empty log section.
        lines = self._read_log_tail(limit=100)
        raw_log = "".join(lines)
        if not raw_log and hasattr(self, "log_view"):
            raw_log = self.log_view.get("1.0", "end-1c")
        log_text = sanitize_report_text(raw_log)[-12000:]
        if not log_text.strip():
            log_text = "[No log output was available when this report was generated.]"
        activity_path = self._app_directory() / "logs" / "agent-activity.jsonl"
        try:
            with activity_path.open("r", encoding="utf-8", errors="replace") as handle:
                activity_text = sanitize_report_text("".join(handle.readlines()[-100:]))[-10000:]
        except OSError:
            activity_text = "[Agent activity history was not available.]"
        exit_code = self.runtime.exit_code if self.runtime is not None else None
        exit_text = str(exit_code) if exit_code is not None else "Not available"
        diagnostics = "\n".join(
            f"- {name.title()}: {variable.get()}"
            for name, variable in self.diag_vars.items()
        )
        body = (
            "## Problem description\n\n"
            "Please describe what happened and what you expected.\n\n"
            "## Diagnostics\n"
            f"- Application version: {__version__}\n"
            f"- Tunnel process exit code: {exit_text}\n"
            f"{diagnostics}\n\n"
            "## Recent sanitized log output\n"
            "```text\n"
            f"{log_text}\n"
            "```\n\n"
            "## Recent agent activity (tool calls and manager actions)\n"
            "```text\n"
            f"{activity_text}\n"
            "```\n\n"
            "Please review this report and remove any private information before submitting."
        )
        # Keep the log out of the URL: browser URL limits can silently truncate
        # large prefilled GitHub issue drafts. Copy the complete report instead.
        self.root.clipboard_clear()
        self.root.clipboard_append(body)
        opened = webbrowser.open(f"{GITHUB_NEW_ISSUE_URL}?title=Bug%20report%3A%20VS%20Code%20MCP%20Bridge")
        if opened:
            self.status.set("Sanitized report copied. Paste it into the GitHub issue form and review it before submitting.")
            messagebox.showinfo(
                "GitHub issue report",
                "The sanitized report has been copied to your clipboard. "
                "Paste it into the issue description (Ctrl+V), review it for "
                "private information, then submit it on GitHub.",
            )
        else:
            self.status.set("Report copied, but the GitHub page could not be opened.")
            messagebox.showwarning(
                "GitHub issue report",
                "The report was copied to your clipboard, but the browser could "
                "not be opened. Open the repository's Issues page and paste the report.",
            )

    def _open_log(self) -> None:
        log_path = (
            self.runtime.log_path
            if self.runtime is not None
            else self._app_directory() / "logs" / "tunnel-client.log"
        )
        try:
            if not log_path.is_file():
                messagebox.showinfo("Tunnel log", "No tunnel log exists yet. Start the tunnel first.")
                return
            os.startfile(str(log_path))
        except (AttributeError, OSError) as exc:
            record_manager_event("Could not open tunnel log", outcome="error", detail=str(exc))
            messagebox.showerror("Tunnel log", str(exc))

    def _exit(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self.tray is not None:
            self.tray.stop()
        if self.runtime is not None:
            try:
                self.runtime.stop()
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.root.destroy()

    @staticmethod
    def _app_directory() -> Path:
        from bridge_manager.config import get_config_directory
        return get_config_directory()


def main() -> None:
    root = tk.Tk()
    SetupWizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
