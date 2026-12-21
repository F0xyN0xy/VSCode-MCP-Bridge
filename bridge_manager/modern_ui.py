"""Modern navigation shell for the existing, fully featured manager.

The original SetupWizard remains the source of truth for configuration, process
lifecycle, Credential Manager, tray integration, diagnostics and updates. This
module changes the presentation layer without duplicating those operations.
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from tkinter import ttk

from bridge_manager import __version__
from bridge_manager.wizard import (
    GITHUB_NEW_ISSUE_URL,
    SetupWizard,
)


class ModernSetupWizard(SetupWizard):
    """Sidebar-based desktop interface using the existing manager workflows."""

    BG = "#11131A"
    SIDEBAR = "#171A23"
    PANEL = "#1C202B"
    PANEL_ALT = "#242938"
    TEXT = "#E8EAF2"
    MUTED = "#9AA3B5"
    ACCENT = "#8B80E8"
    BLUE = "#6BBDF2"
    GREEN = "#55C99A"
    YELLOW = "#E8B96A"
    RED = "#F07E8A"

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=self.BG)
        style.configure("Panel.TFrame", background=self.PANEL)
        style.configure("Sidebar.TFrame", background=self.SIDEBAR)
        style.configure("TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=self.BG, foreground=self.MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 22, "bold"))
        style.configure("PageTitle.TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 17, "bold"))
        style.configure("Subtitle.TLabel", background=self.BG, foreground=self.MUTED, font=("Segoe UI", 9))
        style.configure("SidebarBrand.TLabel", background=self.SIDEBAR, foreground=self.TEXT, font=("Segoe UI", 13, "bold"))
        style.configure("SidebarHint.TLabel", background=self.SIDEBAR, foreground=self.MUTED, font=("Segoe UI", 8))
        style.configure("CardTitle.TLabel", background=self.PANEL, foreground=self.MUTED, font=("Segoe UI", 8, "bold"))
        style.configure("CardValue.TLabel", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 14, "bold"))
        style.configure("TButton", background=self.PANEL_ALT, foreground=self.TEXT, padding=(12, 9), borderwidth=0, font=("Segoe UI", 9, "bold"))
        style.map("TButton", background=[("active", "#343B4E"), ("disabled", self.PANEL)])
        style.configure("Accent.TButton", background=self.ACCENT, foreground="#FFFFFF")
        style.map("Accent.TButton", background=[("active", "#776DCE")])
        style.configure("Nav.TButton", background=self.SIDEBAR, foreground=self.MUTED, padding=(14, 11), anchor="w", font=("Segoe UI", 9, "bold"))
        style.map("Nav.TButton", background=[("active", "#242938")], foreground=[("active", self.TEXT)])
        style.configure("NavSelected.TButton", background="#302D49", foreground="#FFFFFF", padding=(14, 11), anchor="w", font=("Segoe UI", 9, "bold"))
        style.map("NavSelected.TButton", background=[("active", "#393456")], foreground=[("active", "#FFFFFF")])
        style.configure("TEntry", fieldbackground="#121620", foreground=self.TEXT, insertcolor=self.TEXT, padding=8)
        style.configure("TCheckbutton", background=self.PANEL, foreground=self.TEXT)
        style.map("TCheckbutton", background=[("active", self.PANEL)])
        style.configure("TLabelframe", background=self.PANEL, foreground=self.TEXT, bordercolor="#343B4B")
        style.configure("TLabelframe.Label", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 9, "bold"))
        style.configure("TScrollbar", background=self.PANEL_ALT, troughcolor=self.BG, bordercolor=self.BG, arrowsize=12)

    def _build(self) -> None:
        self.root.title("VS Code MCP Bridge")
        self.root.geometry("1160x820")
        self.root.minsize(980, 680)
        self.root.configure(background=self.BG)

        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 14))
        title_area = ttk.Frame(header)
        title_area.pack(side="left", fill="x", expand=True)
        ttk.Label(title_area, text="VS CODE MCP BRIDGE", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title_area, text="Local workspace connector  /  Windows manager", style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))
        self.header_status = tk.Label(
            header, text="● OFFLINE", bg=self.BG, fg=self.MUTED,
            font=("Segoe UI", 9, "bold"),
        )
        self.header_status.pack(side="right", padx=(10, 4), pady=8)

        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)
        self.sidebar = ttk.Frame(body, style="Sidebar.TFrame", width=194, padding=(10, 16))
        self.sidebar.pack(side="left", fill="y", padx=(0, 14))
        self.sidebar.pack_propagate(False)
        ttk.Label(self.sidebar, text="WORKSPACE", style="SidebarBrand.TLabel").pack(anchor="w", padx=8)
        ttk.Label(self.sidebar, text="MANAGER CONSOLE", style="SidebarHint.TLabel").pack(anchor="w", padx=8, pady=(2, 18))

        self.page_host = ttk.Frame(body)
        self.page_host.pack(side="left", fill="both", expand=True)
        self.pages: dict[str, ttk.Frame] = {
            "overview": ttk.Frame(self.page_host, padding=18),
            "configuration": ttk.Frame(self.page_host, padding=18),
            "diagnostics": ttk.Frame(self.page_host, padding=18),
            "activity": ttk.Frame(self.page_host, padding=18),
            "updates": ttk.Frame(self.page_host, padding=18),
            "about": ttk.Frame(self.page_host, padding=18),
        }
        self.dashboard = self.pages["overview"]
        self.setup_tab = self.pages["configuration"]

        self.nav_buttons: dict[str, ttk.Button] = {}
        navigation = (
            ("overview", "◫   Overview"),
            ("configuration", "⚙   Configuration"),
            ("diagnostics", "⌁   Diagnostics"),
            ("activity", "≡   Activity log"),
            ("updates", "↻   Updates"),
            ("about", "ⓘ   About"),
        )
        for key, label in navigation:
            button = ttk.Button(
                self.sidebar, text=label, style="Nav.TButton",
                command=lambda page=key: self._show_page(page),
            )
            button.pack(fill="x", pady=2)
            self.nav_buttons[key] = button

        self._build_dashboard()
        self._build_setup()
        self._build_diagnostics_page()
        self._build_activity_page()
        self._build_updates_page()
        self._build_about_page()

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Label(footer, textvariable=self.status, style="Muted.TLabel", wraplength=760).pack(side="left", fill="x", expand=True)
        ttk.Button(footer, text="Save configuration", command=self._save).pack(side="right")
        self._show_page("overview")

    def _show_page(self, name: str) -> None:
        for page in self.pages.values():
            page.pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        for key, button in self.nav_buttons.items():
            button.configure(style="NavSelected.TButton" if key == name else "Nav.TButton")

    @staticmethod
    def _page_heading(parent: ttk.Frame, title: str, subtitle: str) -> None:
        ttk.Label(parent, text=title, style="PageTitle.TLabel").pack(anchor="w")
        ttk.Label(parent, text=subtitle, style="Muted.TLabel", wraplength=760).pack(anchor="w", pady=(4, 18))

    def _build_dashboard(self) -> None:
        page = self.dashboard
        self._page_heading(
            page, "Connection overview",
            "A clear view of the local tunnel process and the latest connection signals.",
        )

        cards = ttk.Frame(page)
        cards.pack(fill="x", pady=(0, 18))
        card_data = (
            ("process", "TUNNEL PROCESS"),
            ("control", "CONTROL PLANE"),
            ("mcp", "MCP SERVER"),
            ("workspace", "WORKSPACE"),
        )
        for column, (key, label) in enumerate(card_data):
            card = ttk.Frame(cards, style="Panel.TFrame", padding=14)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0))
            ttk.Label(card, text=label, style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=self.diag_vars[key], style="CardValue.TLabel", wraplength=150).pack(anchor="w", pady=(9, 0))
            cards.columnconfigure(column, weight=1, uniform="status")

        connection = ttk.Frame(page, style="Panel.TFrame", padding=18)
        connection.pack(fill="x", pady=(0, 14))
        ttk.Label(connection, text="Tunnel controls", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(
            connection,
            text="Start or stop the tunnel-client session. A running process does not automatically mean the remote control plane or MCP server is healthy.",
            background=self.PANEL, foreground=self.MUTED, wraplength=700,
        ).pack(anchor="w", pady=(5, 14))
        actions = ttk.Frame(connection, style="Panel.TFrame")
        actions.pack(anchor="w")
        self.start_button = ttk.Button(actions, text="▶  Start tunnel", style="Accent.TButton", command=self._start_runtime)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(actions, text="■  Stop tunnel", command=self._stop_runtime, state="disabled")
        self.stop_button.pack(side="left", padx=(0, 8))
        self.restart_button = ttk.Button(actions, text="↻  Restart session", command=self._restart_runtime, state="disabled")
        self.restart_button.pack(side="left")

        next_steps = ttk.Frame(page, style="Panel.TFrame", padding=18)
        next_steps.pack(fill="both", expand=True)
        ttk.Label(next_steps, text="Quick access", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(next_steps, text="Configuration, diagnostics and live logs are separated into their own sections.", background=self.PANEL, foreground=self.MUTED).pack(anchor="w", pady=(4, 14))
        quick = ttk.Frame(next_steps, style="Panel.TFrame")
        quick.pack(anchor="w")
        ttk.Button(quick, text="Configure connection", command=lambda: self._show_page("configuration")).pack(side="left", padx=(0, 8))
        ttk.Button(quick, text="Run diagnostics", command=self._save_and_test).pack(side="left", padx=(0, 8))
        ttk.Button(quick, text="View activity", command=lambda: self._show_page("activity")).pack(side="left")

    def _build_diagnostics_page(self) -> None:
        page = self.pages["diagnostics"]
        self._page_heading(
            page, "Diagnostics",
            "Process state, control-plane activity and MCP readiness are intentionally reported separately.",
        )
        grid = ttk.Frame(page)
        grid.pack(fill="x", pady=(0, 14))
        for index, (key, label) in enumerate((
            ("process", "Tunnel process"),
            ("control", "Control plane"),
            ("mcp", "MCP server"),
            ("workspace", "Workspace"),
        )):
            card = ttk.Frame(grid, style="Panel.TFrame", padding=16)
            card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=5, pady=5)
            ttk.Label(card, text=label.upper(), style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=self.diag_vars[key], style="CardValue.TLabel", wraplength=300).pack(anchor="w", pady=(8, 0))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        details = ttk.Frame(page, style="Panel.TFrame", padding=16)
        details.pack(fill="x", pady=(0, 14))
        ttk.Label(details, text="How to interpret these checks", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(
            details,
            text="The tunnel process indicator is based on the manager's process handle. Control-plane and MCP indicators are inferred from recent tunnel-client log events; they are not a substitute for a remote end-to-end request.",
            background=self.PANEL, foreground=self.MUTED, wraplength=740, justify="left",
        ).pack(anchor="w", pady=(6, 0))
        actions = ttk.Frame(page)
        actions.pack(fill="x", pady=(4, 0))
        ttk.Button(actions, text="Run diagnostics", style="Accent.TButton", command=self._save_and_test).pack(side="left", padx=(0, 8))
        self.report_button = ttk.Button(actions, text="Prepare sanitized issue report", command=self._report_issue, state="disabled")
        self.report_button.pack(side="left")

    def _build_activity_page(self) -> None:
        page = self.pages["activity"]
        subtitle = (
            "Agent tool calls, manager actions and their outcomes. Switch to raw tunnel-client output when investigating connection-level issues."
            if hasattr(self, "_read_agent_activity")
            else "Live tunnel-client output. Review logs before sharing them."
        )
        self._page_heading(page, "Activity log", subtitle)
        toolbar = ttk.Frame(page)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Button(toolbar, text="Open log file", command=self._open_log).pack(side="left", padx=(0, 8))
        ttk.Button(toolbar, text="Copy visible log", command=self._copy_log).pack(side="left", padx=(0, 8))
        if hasattr(self, "_toggle_activity_mode"):
            self.activity_mode_button = ttk.Button(
                toolbar, text="Show tunnel output", command=self._toggle_activity_mode
            )
            self.activity_mode_button.pack(side="left", padx=(0, 8))
        ttk.Label(toolbar, text="Auto-refresh · latest 250 entries", style="Muted.TLabel").pack(side="right")
        panel = ttk.Frame(page, style="Panel.TFrame", padding=10)
        panel.pack(fill="both", expand=True)
        text_frame = ttk.Frame(panel, style="Panel.TFrame")
        text_frame.pack(fill="both", expand=True)
        self.log_view = tk.Text(
            text_frame, height=24, bg="#121620", fg="#CBD3E0",
            insertbackground=self.TEXT, relief="flat", wrap="none",
            font=("Cascadia Mono", 9), padx=12, pady=12, state="disabled",
        )
        vertical = ttk.Scrollbar(text_frame, orient="vertical", command=self.log_view.yview)
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.log_view.xview)
        self.log_view.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.log_view.pack(side="left", fill="both", expand=True)
        vertical.pack(side="right", fill="y")
        horizontal.pack(fill="x")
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

    def _build_updates_page(self) -> None:
        page = self.pages["updates"]
        self._page_heading(
            page, "Update center",
            "Check for the latest stable release and verify the downloaded package before installation.",
        )
        panel = ttk.Frame(page, style="Panel.TFrame", padding=20)
        panel.pack(fill="x")
        ttk.Label(panel, text="VS Code MCP Bridge", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(panel, text=f"Installed version  {__version__}", background=self.PANEL, foreground=self.MUTED).pack(anchor="w", pady=(5, 16))
        self.update_button = ttk.Button(panel, text="Check for updates", style="Accent.TButton", command=self._check_for_updates)
        self.update_button.pack(anchor="w")
        ttk.Label(
            page,
            text="Source/developer runs can check releases but cannot replace their own files. Packaged Windows builds can stage and install a verified update after confirmation.",
            style="Muted.TLabel", wraplength=740,
        ).pack(anchor="w", pady=(14, 0))

    def _build_about_page(self) -> None:
        page = self.pages["about"]
        self._page_heading(page, "About", "Project information and support.")
        panel = ttk.Frame(page, style="Panel.TFrame", padding=20)
        panel.pack(fill="x")
        ttk.Label(panel, text="VS Code MCP Bridge", background=self.PANEL, foreground=self.TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(panel, text=f"Version {__version__}", background=self.PANEL, foreground=self.MUTED).pack(anchor="w", pady=(5, 12))
        ttk.Label(
            panel,
            text="A local workspace connector for VS Code, with a restricted workspace boundary and explicit Git workflow controls.",
            background=self.PANEL, foreground=self.MUTED, wraplength=700,
        ).pack(anchor="w")
        links = ttk.Frame(panel, style="Panel.TFrame")
        links.pack(anchor="w", pady=(16, 0))
        ttk.Button(links, text="Project on GitHub", command=lambda: webbrowser.open("https://github.com/F0xyN0xy/VSCode-MCP-Bridge")).pack(side="left", padx=(0, 8))
        ttk.Button(links, text="Report an issue", command=lambda: webbrowser.open(GITHUB_NEW_ISSUE_URL)).pack(side="left")

    def _build_setup(self) -> None:
        super()._build_setup()
        self._page_heading(
            self.setup_tab, "Configuration",
            "Manage the tunnel credentials, workspace boundary and local runtime components.",
        )


def main() -> None:
    root = tk.Tk()
    ModernSetupWizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
