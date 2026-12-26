"""Styled modal previews. Default focus and Escape always cancel."""
import tkinter as tk
from tkinter import ttk

from safeops.common import json_text
from safeops.gui.widgets import Card, Icon, Table, set_text


class ConfirmationDialog(tk.Toplevel):
    def __init__(self, app, plan):
        super().__init__(app.root)
        ui = app.ui
        self.title("SafeOps · Review and confirm")
        self.configure(bg=ui.colors["background"])
        self.transient(app.root)
        self.result = False
        self.resizable(True, True)
        self.geometry("1060x700")
        self.minsize(860, 550)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _: self.cancel())
        body = ui.frame(self, color="background")
        body.pack(fill="both", expand=True, padx=20, pady=20)
        header = ui.frame(body, color="background")
        header.pack(fill="x", pady=(0, 12))
        Icon(header, ui, "shield", 35, "blue").pack(side="left", padx=(0, 14))
        words = ui.frame(header, color="background")
        words.pack(side="left")
        ui.label(words, plan.title, size=18, bold=True).pack(anchor="w")
        ui.label(words, f"{len(plan.actions)} proposed changes will affect the targets listed below.", color="muted").pack(anchor="w", pady=(4, 0))
        ui.label(body, "Scope: " + plan.scope, color="muted", wraplength=1000).pack(anchor="w", pady=(0, 8))
        for warning in plan.warnings:
            ui.label(body, "• " + warning, color="amber", size=9, wraplength=1000).pack(anchor="w", pady=2)
        notebook = ttk.Notebook(body)
        targets = ui.frame(notebook)
        details = ui.frame(notebook)
        notebook.add(targets, text="All affected targets")
        notebook.add(details, text="Complete operation details")
        table = Table(targets, ui, [("kind", "Operation", 90), ("source", "Current file / process", 430), ("destination", "New destination / state", 440)], height=10)
        table.pack(fill="both", expand=True, padx=12, pady=12)
        rows = []
        for index, action in enumerate(plan.actions):
            source = action.source or (f"{action.process_name} · PID {action.pid} · {action.process_executable}" if action.kind == "terminate" else "New local report")
            destination = action.destination or "Terminated (unsaved work may be lost)"
            rows.append((index, (action.kind, source, destination), {"kind": action.kind, "source": source, "destination": destination}))
        table.set_rows(rows)
        text = ui.text(details)
        ybar = ttk.Scrollbar(details, command=text.yview)
        text.configure(yscrollcommand=ybar.set)
        ybar.pack(side="right", fill="y", pady=12)
        text.pack(fill="both", expand=True, padx=12, pady=12)
        set_text(text, json_text(plan.preview()))
        for action in plan.actions:
            if action.kind == "export":
                report = ui.frame(notebook)
                notebook.add(report, text="Complete report content")
                content = ui.text(report)
                scrollbar = ttk.Scrollbar(report, command=content.yview)
                content.configure(yscrollcommand=scrollbar.set)
                scrollbar.pack(side="right", fill="y", pady=12)
                content.pack(fill="both", expand=True, padx=12, pady=12)
                set_text(content, action.payload.decode("utf-8-sig"))
        self.reviewed = tk.BooleanVar(value=False)
        buttons = ui.frame(body, color="background")
        buttons.pack(side="bottom", fill="x")
        ttk.Checkbutton(body, text="I reviewed the complete preview and approve this exact batch.", variable=self.reviewed,
                        command=self.update_apply).pack(side="bottom", anchor="w", pady=(0, 12))
        notebook.pack(fill="both", expand=True, pady=(12, 12))
        ui.label(buttons, "Approval is single-use. Changed targets require a new preview.", color="muted", size=9).pack(side="left")
        self.apply = ui.button(buttons, f"Apply these {len(plan.actions)} changes", self.confirm, primary=True)
        self.apply.pack(side="right", padx=(10, 0))
        self.apply.configure(state="disabled")
        cancel = ui.button(buttons, "Cancel", self.cancel)
        cancel.pack(side="right")
        self.update_idletasks()
        x = app.root.winfo_rootx() + max(0, (app.root.winfo_width() - self.winfo_width()) // 2)
        y = app.root.winfo_rooty() + max(0, (app.root.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")
        self.grab_set()
        cancel.focus_set()

    def update_apply(self):
        self.apply.configure(state="normal" if self.reviewed.get() else "disabled")

    def confirm(self):
        if self.reviewed.get():
            self.result = True
            self.destroy()

    def cancel(self):
        self.result = False
        self.destroy()


def show_operation_result(app, result):
    window = tk.Toplevel(app.root)
    window.title("SafeOps · Operation report")
    window.configure(bg=app.ui.colors["background"])
    window.transient(app.root)
    window.geometry("980x630")
    body = app.ui.frame(window, color="background")
    body.pack(fill="both", expand=True, padx=20, pady=20)
    app.ui.label(body, "Operation report", size=20, bold=True).pack(anchor="w")
    app.ui.label(body, f"{result.successes} completed and verified · {result.failures} failed or skipped", color="green" if result.failures == 0 else "amber").pack(anchor="w", pady=(8, 14))
    if result.journal_error:
        app.ui.label(body, result.journal_error, color="red", wraplength=930).pack(anchor="w", pady=(0, 10))
    text = app.ui.text(body)
    scrollbar = ttk.Scrollbar(body, command=text.yview)
    text.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    text.pack(fill="both", expand=True)
    set_text(text, json_text(result))
    app.ui.button(body, "Close", window.destroy).pack(anchor="e", pady=(12, 0))
    window.bind("<Escape>", lambda _: window.destroy())
