"""SafeOps runtime preferences. Confirmation can never be disabled."""
from dataclasses import asdict
import tkinter as tk
from tkinter import ttk

from safeops.config import Settings
from safeops.gui.widgets import Card, ScrollPage, DARK, LIGHT


class SettingsPanel(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, ui)
        app.page_header(self.body, "Settings", "Preferences affect SafeOps' own runtime data. Consequential operations always require confirmation.")
        appearance = Card(self.body, ui, "Appearance & Monitoring", "monitor")
        appearance.pack(fill="x", pady=(0, 12))
        alerts = Card(self.body, ui, "Resource Alerts", "activity")
        alerts.pack(fill="x", pady=(0, 12))
        safety = Card(self.body, ui, "Safety & Local Data", "shield")
        safety.pack(fill="x", pady=(0, 12))
        self.variables = {}
        data = asdict(app.controller.settings)
        fields = [(appearance, "theme", "Theme", ("dark", "light")),
                  (appearance, "refresh_seconds", "Monitoring refresh (seconds)", (1, 30)),
                  (alerts, "cpu_threshold", "High CPU (%)", (1, 100)), (alerts, "ram_threshold", "High RAM (%)", (1, 100)),
                  (alerts, "disk_threshold", "High system drive space used (%)", (1, 100)),
                  (alerts, "temperature_threshold", "High CPU / GPU temperature (°C)", (30, 120)),
                  (safety, "history_days", "History retention (days)", (1, 365)),
                  (safety, "report_format", "Default report format", ("TXT", "CSV", "JSON"))]
        for card, name, title, values in fields:
            row = ui.frame(card.content)
            row.pack(fill="x", pady=6)
            ui.label(row, title).pack(side="left")
            variable = tk.StringVar(value=str(data[name]))
            self.variables[name] = variable
            if isinstance(values[0], int):
                widget = ttk.Spinbox(row, from_=values[0], to=values[1], textvariable=variable, width=12)
            else:
                widget = ttk.Combobox(row, values=values, textvariable=variable, width=14, state="readonly")
            widget.pack(side="right")
        for card, name, title in ((alerts, "alert_notifications", "Show non-destructive in-app alert notifications"),
                                  (safety, "stop_on_error", "Stop a batch after any file error (recommended)")):
            variable = tk.BooleanVar(value=data[name])
            self.variables[name] = variable
            ttk.Checkbutton(card.content, text=title, variable=variable).pack(anchor="w", pady=7)
        ui.label(safety.content, "Confirmation: Always required · Overwrites: Always refused · Administrator elevation: Never automatic",
                 color="green", size=10).pack(anchor="w", pady=(12, 6))
        ui.label(safety.content, "Safety and verification failures always stop execution. Alerts never move files, kill processes or modify Windows.",
                 color="muted", size=9).pack(anchor="w", pady=(0, 12))
        ui.label(safety.content, "Runtime data: " + str(app.controller.data_dir), color="muted", size=9).pack(anchor="w")
        ui.button(self.body, "Save SafeOps settings", self.save, primary=True).pack(anchor="e", pady=8)

    def save(self):
        if self.app.busy:
            self.app.notice("Wait for the current task to finish before saving settings.")
            return
        try:
            data = {name: variable.get() for name, variable in self.variables.items()}
            for name in ("refresh_seconds", "cpu_threshold", "ram_threshold", "disk_threshold", "temperature_threshold", "history_days"):
                data[name] = int(data[name])
            settings = Settings(**data).validate()
            self.app.controller.save_settings(settings)
        except (ValueError, OSError) as exc:
            self.app.notice(f"Settings were not saved: {exc}")
            return
        if self.app.ui.colors["background"] != (DARK if settings.theme == "dark" else LIGHT)["background"]:
            self.app.rebuild_theme()
        self.app.status("Settings saved in SafeOps' runtime directory.")
