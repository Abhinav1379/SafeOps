"""Searchable local audit history with full operation details."""
import json
import tkinter as tk
from tkinter import ttk

from safeops.common import json_text
from safeops.gui.widgets import Card, Table, ScrollPage, set_text


class HistoryPanel(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, ui)
        app.page_header(self.body, "Local History", "Scans, diagnostics, report exports and approved actions. Stored only in SafeOps' local runtime directory.")
        bar = ui.frame(self.body, color="background")
        bar.pack(fill="x", pady=(0, 12))
        self.search = tk.StringVar()
        ttk.Entry(bar, textvariable=self.search, width=45).pack(side="left")
        ui.button(bar, "Refresh", self.refresh).pack(side="right")
        ui.button(bar, "Export history report", lambda: app.navigate("Reports")).pack(side="right", padx=10)
        self.search.trace_add("write", lambda *_: self.refresh())
        card = Card(self.body, ui, "Audit Journal", "history")
        card.pack(fill="both", expand=True, pady=(0, 12))
        self.table = Table(card.content, ui, [("time", "Timestamp (UTC)", 190), ("operation", "Operation", 180), ("target", "Target", 370),
                                            ("result", "Result", 330), ("success", "State", 90)], height=13)
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<<TreeviewSelect>>", lambda _: self.show_details())
        detail = Card(self.body, ui, "Selected Entry", "file")
        detail.pack(fill="x")
        self.detail = ui.text(detail.content, height=7)
        self.detail.pack(fill="x")
        set_text(self.detail, "Select a journal entry to inspect the recorded result and errors.")
        self.rows = {}
        self.refresh()

    def refresh(self):
        rows = self.app.controller.history.list(search=self.search.get())
        self.rows = {str(row["id"]): row for row in rows}
        self.table.set_rows([(row["id"], (row["timestamp"], row["operation"], row["target"], row["result"], "Recorded" if row["success"] else "Failed / skipped"),
                              {"time": row["timestamp"], "operation": row["operation"], "target": row["target"], "result": row["result"], "success": row["success"]},
                              () if row["success"] else ("warning",)) for row in rows])

    def show_details(self):
        selected = self.table.tree.selection()
        if selected:
            row = dict(self.rows[selected[0]])
            row["details"] = json.loads(row["details"])
            set_text(self.detail, json_text(row))
