"""Process search, filters, details and a separate guarded termination preview."""
from dataclasses import asdict
import tkinter as tk
from tkinter import ttk

from safeops.common import format_bytes, json_text
from safeops.gui.widgets import Card, Table, ScrollPage, set_text


class ProcessPanel(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        super().__init__(parent, self.ui)
        ui = self.ui
        app.page_header(self.body, "Process Manager", "Inspect first. Critical, system, application and SafeOps processes are protected.")
        bar = ui.frame(self.body, color="background")
        bar.pack(fill="x", pady=(0, 12))
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="All processes")
        ttk.Entry(bar, textvariable=self.search, width=32).pack(side="left", padx=(0, 10))
        ttk.Combobox(bar, textvariable=self.filter, values=("All processes", "Current user", "Running", "Over 100 MB"), state="readonly", width=20).pack(side="left")
        ui.button(bar, "Inspect selected process", self.inspect).pack(side="right")
        self.search.trace_add("write", lambda *_: self.render())
        self.filter.trace_add("write", lambda *_: self.render())
        card = Card(self.body, ui, "Running Processes", "process")
        card.pack(fill="both", expand=True, pady=(0, 12))
        self.table = Table(card.content, ui, [("name", "Process", 190), ("pid", "PID", 80), ("cpu", "CPU %", 80),
                                           ("memory", "Memory", 100), ("status", "Status", 100), ("user", "User", 180), ("exe", "Executable path", 400)], height=13)
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<Double-1>", lambda _: self.inspect())
        self.count = ui.label(card.content, "Collecting processes…", color="muted", size=9)
        self.count.pack(anchor="w", pady=(8, 0))
        details = Card(self.body, ui, "Process Details", "file")
        details.pack(fill="x")
        self.detail = ui.text(details.content, height=7)
        self.detail.pack(fill="x")
        set_text(self.detail, "Select a process and inspect its current identity. Access-denied fields are Unavailable.")
        bottom = ui.frame(details.content)
        bottom.pack(fill="x", pady=(8, 0))
        ui.label(bottom, "Termination can discard unsaved work. There is no automatic termination.", size=9, color="muted").pack(side="left")
        self.terminate = ui.button(bottom, "Preview termination…", self.preview_termination, danger=True)
        self.terminate.pack(side="right")
        self.terminate.configure(state="disabled")
        self.inspected = None

    def update_live(self, *_):
        self.render()

    def render(self):
        query, filter = self.search.get().casefold(), self.filter.get()
        rows = self.app.controller.process_rows
        own_user = next((row.user for row in rows if row.pid == self.app.pid), None)
        chosen = []
        for row in rows:
            if query and query not in f"{row.name} {row.pid} {row.executable or ''} {row.user or ''}".casefold(): continue
            if filter == "Current user" and (not own_user or row.user != own_user): continue
            if filter == "Running" and row.status != "running": continue
            if filter == "Over 100 MB" and (row.memory_bytes or 0) <= 100 * 1024 * 1024: continue
            chosen.append(row)
        self.table.set_rows([(row.pid, (row.name, row.pid, f"{row.cpu_percent:.1f}%" if row.cpu_percent is not None else "Unavailable",
                                       format_bytes(row.memory_bytes), row.status or "Unavailable", row.user or "Unavailable", row.executable or "Unavailable"),
                              {"name": row.name, "pid": row.pid, "cpu": row.cpu_percent, "memory": row.memory_bytes,
                               "status": row.status or "", "user": row.user or "", "exe": row.executable or ""}) for row in chosen])
        self.count.configure(text=f"{len(chosen)} shown / {len(rows)} discovered · click a column to sort · CPU normalized across logical processors; two-sample warmup")

    def inspect(self, pid=None):
        selected = self.table.tree.selection()
        if pid is None:
            if not selected:
                self.app.notice("Select a process to inspect.")
                return
            pid = int(selected[0])
        self.app.job("Inspecting process", lambda: self.app.controller.processes.inspect(pid), self.render_details)

    def render_details(self, record):
        self.inspected = record
        data = {key: value if value is not None else "Unavailable" for key, value in asdict(record).items()}
        set_text(self.detail, json_text(data))
        self.terminate.configure(state="normal")

    def preview_termination(self):
        if self.inspected is not None:
            pid = self.inspected.pid
            self.app.job("Checking process safety", lambda: self.app.controller.processes.plan_termination(pid), self.app.confirm_and_execute)
