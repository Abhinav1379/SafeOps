"""Honest Windows inventory, read-only startup inspection and bounded log summaries."""
import tkinter as tk
from tkinter import ttk

from safeops.common import json_text
from safeops.gui.widgets import Card, Table, set_text


class DiagnosticsPanel(tk.Frame):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, bg=ui.colors["background"])
        app.page_header(self, "Windows Diagnostics", "Read-only inventory, startup inspection and recent event summaries. No repair, tweaks or startup changes.")
        bar = ui.frame(self, color="background")
        bar.pack(fill="x", pady=(0, 12))
        ui.label(bar, "Results describe observed information; they do not certify system integrity.", color="muted", size=9).pack(side="left")
        ui.button(bar, "Run Full Diagnostics", app.run_diagnostics, primary=True).pack(side="right")
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)
        self.inventory_tab = ui.frame(notebook)
        self.startup_tab = ui.frame(notebook)
        self.logs_tab = ui.frame(notebook)
        for title, tab in (("System information", self.inventory_tab), ("Startup inspection", self.startup_tab), ("Event summaries", self.logs_tab)):
            notebook.add(tab, text=title)
        self.inventory = ui.text(self.inventory_tab, height=25)
        ybar = ttk.Scrollbar(self.inventory_tab, command=self.inventory.yview)
        self.inventory.configure(yscrollcommand=ybar.set)
        ybar.pack(side="right", fill="y", pady=12)
        self.inventory.pack(fill="both", expand=True, padx=12, pady=12)
        set_text(self.inventory, "Run diagnostics to inspect Windows version/build, CPU, RAM, GPU, motherboard and storage.")
        ui.label(self.startup_tab, "Windows Run/RunOnce entries and Startup folders. Unknown enabled states display Unavailable. No disable control is provided.",
                 color="muted", size=9).pack(anchor="w", padx=12, pady=12)
        self.startup = Table(self.startup_tab, ui, [("name", "Application", 240), ("location", "Location / launch entry", 600),
                                                   ("source", "Source", 200), ("state", "State", 130)], height=16)
        self.startup.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.startup_warnings = ui.label(self.startup_tab, "", color="muted", size=9)
        self.startup_warnings.pack(anchor="w", padx=12, pady=(0, 12))
        ui.label(self.logs_tab, "Up to 200 recent records from each accessible System/Application log. Full messages and user identifiers are omitted.",
                 color="muted", size=9).pack(anchor="w", padx=12, pady=12)
        self.logs = ui.text(self.logs_tab, height=23)
        self.logs.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        set_text(self.logs, "No event summary has been run.")
        if app.controller.inventory: self.render(app.controller.inventory)

    def render(self, inventory):
        data = {key: value for key, value in inventory.items() if key not in {"startup", "events"}}
        for name in ("gpu", "motherboard", "system"):
            if not data.get(name): data[name] = "Unavailable"
        set_text(self.inventory, json_text(data))
        startup = inventory["startup"]
        self.startup.set_rows([(index, (row["application"], row["location"], row["source"], row["state"]),
                               {"name": row["application"], "location": row["location"], "source": row["source"], "state": row["state"]}) for index, row in enumerate(startup["entries"])])
        self.startup_warnings.configure(text=" · ".join(startup["errors"])[:200] or f"{len(startup['entries'])} startup entries inspected; no settings changed.")
        set_text(self.logs, json_text(inventory["events"]))
