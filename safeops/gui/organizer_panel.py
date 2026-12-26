"""Editable batch selection, complete move previews and verified inverse moves."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from safeops.common import format_bytes, json_text
from safeops.gui.widgets import Card, Table, ScrollPage, set_text


class OrganizerPanel(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, ui)
        app.page_header(self.body, "Safe File Organizer", "Analyze → select proposed moves → preview → confirm once → execute → verify → report.")
        controls = Card(self.body, ui, "Choose a Personal Folder", "folder")
        controls.pack(fill="x", pady=(0, 12))
        row = ui.frame(controls.content)
        row.pack(fill="x")
        self.path = tk.StringVar()
        ttk.Entry(row, textvariable=self.path).pack(side="left", fill="x", expand=True, padx=(0, 10))
        ui.button(row, "Browse…", self.browse).pack(side="left", padx=(0, 10))
        self.mode = tk.StringVar(value="Category")
        ttk.Combobox(row, textvariable=self.mode, values=("Category", "Extension", "Custom rules"), width=16, state="readonly").pack(side="left", padx=(0, 10))
        ui.button(row, "Analyze folder", self.analyze, primary=True).pack(side="left")
        row2 = ui.frame(controls.content)
        row2.pack(fill="x", pady=(10, 0))
        ui.label(row2, "Custom rules (JSON)", color="muted", size=9).pack(side="left", padx=(0, 10))
        self.rules = tk.StringVar(value='{".pdf": "Documents", ".jpg": "Photos"}')
        ttk.Entry(row2, textvariable=self.rules).pack(side="left", fill="x", expand=True)
        ui.label(controls.content, "Only top-level personal files are considered. No overwrites, cross-drive moves, links, applications or system files.", color="muted", size=9).pack(anchor="w", pady=(9, 0))
        preview = Card(self.body, ui, "Proposed Changes", "list")
        preview.pack(fill="both", expand=True, pady=(0, 12))
        bar = ui.frame(preview.content)
        bar.pack(fill="x", pady=(0, 8))
        self.count = ui.label(bar, "Analyze a folder to generate a preview.", color="muted")
        self.count.pack(side="left")
        ui.button(bar, "Select none", lambda: self.select_all(False)).pack(side="right", padx=(6, 0))
        ui.button(bar, "Select all", lambda: self.select_all(True)).pack(side="right")
        self.table = Table(preview.content, ui, [("include", "Include", 75), ("name", "Filename", 180), ("size", "Size", 100),
                                               ("source", "Current path", 350), ("destination", "Proposed destination", 420)], height=8)
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<Button-1>", self.toggle)
        self.table.tree.bind("<space>", self.toggle_selected)
        self.plan = None
        self.selected = set()
        bottom = ui.frame(preview.content)
        bottom.pack(fill="x", pady=(10, 0))
        ui.label(bottom, "Click Include or press Space to edit the selection. No changes happen during analysis.", color="muted", size=9).pack(side="left")
        self.apply = ui.button(bottom, "Review & confirm selected…", self.preview, primary=True)
        self.apply.pack(side="right")
        self.apply.configure(state="disabled")
        detail = Card(self.body, ui, "Skipped Files & Operation Results", "history")
        detail.pack(fill="x")
        self.details = ui.text(detail.content, height=6)
        self.details.pack(fill="x")
        set_text(self.details, "Failures, collisions and protected paths will be explained here.")
        ui.button(detail.content, "Preview undo of last verified moves…", self.undo).pack(anchor="e", pady=(8, 0))
        if app.controller.analysis:
            self.path.set(app.controller.analysis.plan.scope)
            self.render_analysis(app.controller.analysis)

    def browse(self):
        folder = filedialog.askdirectory(parent=self.app.root, title="Choose personal files to organize")
        if folder: self.path.set(folder)

    def analyze(self):
        root = self.path.get()
        mode = {"Category": "category", "Extension": "extension", "Custom rules": "rules"}[self.mode.get()]
        try:
            rules = json.loads(self.rules.get()) if mode == "rules" else None
        except ValueError as exc:
            self.app.notice(f"Custom rules are not valid JSON: {exc}")
            return
        self.app.job("Analyzing proposed file organization", lambda: self.app.controller.analyze_organization(root, mode, rules, self.app.cancel_event),
                     self.render_analysis, cancellable=True)

    def render_analysis(self, analysis):
        self.plan = analysis.plan
        self.selected = set(range(len(self.plan.actions)))
        self.render_selection()
        set_text(self.details, json_text({"skipped": analysis.skipped, "notes": self.plan.warnings}))
        self.app.refresh_history()

    def render_selection(self):
        if self.plan is None: return
        self.table.set_rows([(index, ("Yes" if index in self.selected else "No", Path(action.source).name, format_bytes(action.file_identity.size), action.source, action.destination),
                              {"include": index in self.selected, "name": Path(action.source).name, "size": action.file_identity.size,
                               "source": action.source, "destination": action.destination}) for index, action in enumerate(self.plan.actions)])
        self.count.configure(text=f"{len(self.selected)} selected / {len(self.plan.actions)} proposed moves")
        self.apply.configure(state="normal" if self.selected else "disabled")

    def select_all(self, enabled):
        self.selected = set(range(len(self.plan.actions))) if enabled and self.plan else set()
        self.render_selection()

    def toggle(self, event):
        if self.table.tree.identify_column(event.x) != "#1": return
        iid = self.table.tree.identify_row(event.y)
        if iid:
            index = int(iid)
            self.selected.symmetric_difference_update({index})
            self.render_selection()

    def toggle_selected(self, _):
        for iid in self.table.tree.selection(): self.selected.symmetric_difference_update({int(iid)})
        self.render_selection()
        return "break"

    def preview(self):
        if self.plan and self.selected:
            self.app.confirm_and_execute(self.plan.selected(self.selected))

    def undo(self):
        self.app.job("Checking files for reliable undo", self.app.controller.preview_undo, self.app.confirm_and_execute)

    def operation_finished(self, result):
        set_text(self.details, json_text(result))
        self.apply.configure(state="disabled")
        self.plan = None
