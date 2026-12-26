"""Generate first, review complete content, then preview and approve export."""
import tkinter as tk
from tkinter import filedialog, ttk
from datetime import datetime

from safeops.gui.widgets import Card, set_text


REPORT_KINDS = ("System information", "Monitoring", "Processes", "Storage", "Duplicates", "Network diagnostics",
                "Network probe", "File organization", "Operation history", "Last operation")


class ReportsPanel(tk.Frame):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, bg=ui.colors["background"])
        app.page_header(self, "Local Reports", "Generate and review local TXT, CSV and JSON reports. Export requires a destination preview and confirmation.")
        controls = Card(self, ui, "Report Builder", "reports")
        controls.pack(fill="x", pady=(0, 12))
        row = ui.frame(controls.content)
        row.pack(fill="x")
        self.kind = tk.StringVar(value="System information")
        self.format = tk.StringVar(value=app.controller.settings.report_format)
        ttk.Combobox(row, textvariable=self.kind, values=REPORT_KINDS, state="readonly", width=30).pack(side="left", padx=(0, 10))
        ttk.Combobox(row, textvariable=self.format, values=("TXT", "CSV", "JSON"), state="readonly", width=10).pack(side="left", padx=(0, 10))
        ui.button(row, "Generate preview", self.generate, primary=True).pack(side="left")
        self.export = ui.button(row, "Preview export…", self.export_report)
        self.export.pack(side="right")
        self.export.configure(state="disabled")
        ui.label(controls.content, "Reports may contain local paths, process names and IP addresses. CSV values are escaped against spreadsheet formula injection.",
                 color="muted", size=9).pack(anchor="w", pady=(10, 0))
        content = Card(self, ui, "Complete Report Preview", "file")
        content.pack(fill="both", expand=True)
        self.preview = ui.text(content.content, height=25)
        ybar = ttk.Scrollbar(content.content, command=self.preview.yview)
        self.preview.configure(yscrollcommand=ybar.set)
        ybar.pack(side="right", fill="y")
        self.preview.pack(fill="both", expand=True)
        set_text(self.preview, "Choose a report type and generate its preview. Run the relevant scan first if no data is available.")
        self.payload = None
        self.generated_format = None
        self.generated_kind = None
        self.kind.trace_add("write", lambda *_: self.invalidate())
        self.format.trace_add("write", lambda *_: self.invalidate())

    def invalidate(self):
        self.payload = None
        self.export.configure(state="disabled")

    def generate(self):
        kind, format = self.kind.get(), self.format.get()

        def show(payload):
            self.payload, self.generated_format, self.generated_kind = payload, format, kind
            set_text(self.preview, payload.decode("utf-8-sig"))
            self.export.configure(state="normal")

        self.app.job("Generating local report preview", lambda: self.app.controller.build_report(kind, format), show)

    def export_report(self):
        if self.payload is None: return
        format, kind, payload = self.generated_format, self.generated_kind, self.payload
        filename = "SafeOps-" + kind.lower().replace(" ", "-") + "-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "." + format.lower()
        destination = filedialog.asksaveasfilename(parent=self.app.root, title="Choose a new report filename", initialfile=filename,
                                                  defaultextension="." + format.lower(), filetypes=[(format + " report", "*." + format.lower())], confirmoverwrite=False)
        if destination:
            self.app.job("Planning report export", lambda: self.app.controller.preview_export(destination, payload), self.app.confirm_and_execute)
