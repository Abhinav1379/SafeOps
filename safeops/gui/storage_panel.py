"""Drive overview, directory breakdown, large files and duplicate groups."""
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path

from safeops.common import format_bytes, json_text
from safeops.gui.widgets import Card, Table, set_text


class StoragePanel(tk.Frame):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, bg=ui.colors["background"])
        app.page_header(self, "Storage Analyzer", "Read-only scans. Links, cloud placeholders and hard links are skipped; nothing is cleaned automatically.")
        self.path = tk.StringVar(value=app.controller.scan.root if app.controller.scan else "")
        bar = ui.frame(self, color="background")
        bar.pack(fill="x", pady=(0, 12))
        ttk.Entry(bar, textvariable=self.path).pack(side="left", fill="x", expand=True, padx=(0, 10))
        ui.button(bar, "Browse…", self.browse).pack(side="left", padx=(0, 8))
        ui.button(bar, "Scan folder", self.scan, primary=True).pack(side="left", padx=(0, 8))
        ui.button(bar, "Cancel scan", app.cancel_scan).pack(side="left")
        drive = Card(self, ui, "Drive Overview", "disk")
        drive.pack(fill="x", pady=(0, 12))
        self.drives = Table(drive.content, ui, [("drive", "Drive", 160), ("type", "Filesystem", 120), ("used", "Used", 130),
                                              ("free", "Free", 130), ("total", "Capacity", 130), ("percent", "% used", 90)], height=3)
        self.drives.pack(fill="x")
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)
        self.large_tab = ui.frame(notebook)
        self.types_tab = ui.frame(notebook)
        self.folders_tab = ui.frame(notebook)
        self.duplicates_tab = ui.frame(notebook)
        self.errors_tab = ui.frame(notebook)
        for name, tab in (("Large files", self.large_tab), ("File types", self.types_tab), ("Folders", self.folders_tab), ("Duplicates", self.duplicates_tab), ("Scan details", self.errors_tab)):
            notebook.add(tab, text=name)
        self.summary = ui.label(self.large_tab, "Select a folder and run a read-only scan.", color="muted")
        self.summary.pack(anchor="w", padx=12, pady=12)
        self.large = Table(self.large_tab, ui, [("name", "Filename", 220), ("size", "Size", 130), ("type", "Type", 100), ("path", "Full path", 650)], height=12)
        self.large.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.types = Table(self.types_tab, ui, [("type", "Extension", 180), ("count", "File count", 160), ("size", "Total size", 350)])
        self.types.pack(fill="both", expand=True, padx=12, pady=12)
        self.folders = Table(self.folders_tab, ui, [("name", "Top-level folder", 350), ("count", "File count", 160), ("size", "Total size", 250)])
        self.folders.pack(fill="both", expand=True, padx=12, pady=12)
        dbar = ui.frame(self.duplicates_tab)
        dbar.pack(fill="x", padx=12, pady=12)
        ui.button(dbar, "Find duplicates (SHA-256)", self.find_duplicates, primary=True).pack(side="left")
        self.duplicate_label = ui.label(dbar, "No copy is preselected.", color="muted", size=9)
        self.duplicate_label.pack(side="left", padx=15)
        self.duplicate_table = Table(self.duplicates_tab, ui, [("group", "Group", 65), ("name", "Filename", 180), ("size", "Size", 100),
                                                           ("path", "Full path", 550), ("hash", "SHA-256", 240)], height=11, selectmode="extended")
        self.duplicate_table.pack(fill="both", expand=True, padx=12)
        self.duplicate_paths = {}
        review = ui.frame(self.duplicates_tab)
        review.pack(fill="x", padx=12, pady=12)
        self.review_folder = tk.StringVar()
        ui.label(review, "Review folder", color="muted").pack(side="left", padx=(0, 10))
        ttk.Entry(review, textvariable=self.review_folder).pack(side="left", fill="x", expand=True, padx=(0, 10))
        ui.button(review, "Preview selected moves…", self.preview_duplicates).pack(side="right")
        ui.label(self.duplicates_tab, "Ctrl/Shift-click to choose copies yourself. Moves preserve relative paths. No delete or Recycle Bin action is provided.",
                 color="muted", size=9).pack(anchor="w", padx=12, pady=(0, 12))
        self.errors = ui.text(self.errors_tab, height=16)
        self.errors.pack(fill="both", expand=True, padx=12, pady=12)
        set_text(self.errors, "No scan yet.")
        if app.controller.scan: self.render_scan(app.controller.scan)
        if app.controller.duplicates: self.render_duplicates(app.controller.duplicates)
        self.update_live(None, [], app.controller.drive_rows)

    def browse(self):
        path = filedialog.askdirectory(parent=self.app.root, title="Choose a folder for read-only analysis")
        if path: self.path.set(path)

    def scan(self):
        path = self.path.get()
        if not path:
            self.app.notice("Choose a folder first.")
            return
        self.app.job("Scanning folder (read-only)", lambda: self.app.controller.scan_storage(path, self.app.cancel_event,
                     lambda count, size: self.app.progress(f"Scanned {count:,} files · {format_bytes(size)}")), self.render_scan, cancellable=True)

    def render_scan(self, scan):
        complete = " · INCOMPLETE" if scan.truncated or scan.cancelled else ""
        self.summary.configure(text=f"{scan.file_count:,} files · {scan.folder_count:,} folders · {format_bytes(scan.total_bytes)} · {scan.skipped:,} skipped{complete}")
        self.large.set_rows([(file.path, (Path(file.path).name, format_bytes(file.size), file.extension, file.path),
                              {"name": Path(file.path).name, "size": file.size, "type": file.extension, "path": file.path}) for file in scan.largest_files])
        self.types.set_rows([(name, (name, data["count"], format_bytes(data["bytes"])), {"type": name, "count": data["count"], "size": data["bytes"]}) for name, data in scan.by_type.items()])
        self.folders.set_rows([(name, (name, data["count"], format_bytes(data["bytes"])), {"name": name, "count": data["count"], "size": data["bytes"]}) for name, data in scan.folders.items()])
        set_text(self.errors, json_text({"root": scan.root, "timestamp": scan.timestamp, "cancelled": scan.cancelled,
                                        "truncated": scan.truncated, "skipped": scan.skipped, "errors": scan.errors,
                                        "limits": "200,000 files per scan; largest-file table shows up to 500. Reports include all scanned records."}))
        self.duplicate_table.set_rows([])
        self.duplicate_paths = {}
        self.duplicate_label.configure(text="Scan complete. Click Find duplicates to compare contents.")
        self.review_folder.set(str(Path(scan.root) / "SafeOps review"))
        self.app.refresh_history()

    def find_duplicates(self):
        self.app.job("Comparing duplicate candidates (read-only)", lambda: self.app.controller.find_duplicates(self.app.cancel_event,
                     lambda count, _: self.app.progress(f"Hashed {count:,} candidate files")), self.render_duplicates, cancellable=True)

    def render_duplicates(self, result):
        rows, self.duplicate_paths = [], {}
        for index, group in enumerate(result.groups, 1):
            for path in group.paths:
                iid = f"{index}:{path}"
                self.duplicate_paths[iid] = path
                rows.append((iid, (index, Path(path).name, format_bytes(group.size), path, group.sha256),
                             {"group": index, "name": Path(path).name, "size": group.size, "path": path, "hash": group.sha256}))
        self.duplicate_table.set_rows(rows)
        self.duplicate_table.tree.selection_set(())
        self.duplicate_label.configure(text=f"{len(result.groups)} groups · {result.hashed_files} files hashed" + (" · INCOMPLETE; moves blocked" if result.incomplete else " · choose copies yourself"))
        if result.errors:
            set_text(self.errors, json_text({"duplicate_errors": result.errors, "incomplete": result.incomplete}))
        self.app.refresh_history()

    def preview_duplicates(self):
        paths = [self.duplicate_paths[iid] for iid in self.duplicate_table.tree.selection()]
        if not paths:
            self.app.notice("Select the duplicate copies you want to move.")
            return
        folder = self.review_folder.get()
        self.app.job("Planning selected duplicate moves", lambda: self.app.controller.preview_duplicates(paths, folder), self.app.confirm_and_execute)

    def update_live(self, _, __, drives):
        self.drives.set_rows([(drive["mountpoint"], (drive["device"], drive["filesystem"], format_bytes(drive["used"]), format_bytes(drive["free"]),
                                                     format_bytes(drive["total"]), f"{drive['percent']:.1f}%" if drive["percent"] is not None else "Unavailable"),
                              {"drive": drive["device"], "type": drive["filesystem"], "used": drive["used"], "free": drive["free"], "total": drive["total"], "percent": drive["percent"]}) for drive in drives])
