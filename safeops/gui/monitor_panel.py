"""Live read-only charts and the bounded session sample history."""
from dataclasses import asdict
from tkinter import ttk

from safeops.common import format_bytes, format_uptime
from safeops.gui.dashboard import percent
from safeops.gui.widgets import Card, MetricCard, ScrollPage, Table


class MonitorPanel(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        super().__init__(parent, app.ui)
        ui = self.ui
        app.page_header(self.body, "System Monitor", "Live measurements, measured rates and session history. No system settings are changed.")
        controls = ui.frame(self.body, color="background")
        controls.pack(fill="x", pady=(0, 14))
        self.refresh_label = ui.label(controls, f"Refresh every {app.controller.settings.refresh_seconds} seconds", color="muted")
        self.refresh_label.pack(side="left")
        ui.button(controls, "Configure refresh & alerts", lambda: app.navigate("Settings")).pack(side="right")
        row = ui.frame(self.body, color="background")
        row.pack(fill="x", pady=(0, 12))
        self.metrics = {}
        for index, (name, icon, color) in enumerate((("CPU", "cpu", "blue"), ("RAM", "ram", "purple"), ("GPU", "gpu", "green"), ("Network", "wifi", "network"))):
            row.columnconfigure(index, weight=1, uniform="metrics")
            metric = MetricCard(row, ui, name, icon, color)
            metric.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 6, 0 if index == 3 else 6))
            metric.chart.configure(height=100)
            self.metrics[name] = metric
        details = Card(self.body, ui, "Hardware & Activity", "monitor")
        details.pack(fill="x", pady=(0, 12))
        self.details = Table(details.content, ui, [("metric", "Measurement", 250), ("value", "Current value", 400)], height=8)
        self.details.pack(fill="x")
        history = Card(self.body, ui, "Session History", "chart", lambda: app.navigate("Reports"), "Export report  →")
        history.pack(fill="both", expand=True)
        self.history = Table(history.content, ui, [("time", "Timestamp (UTC)", 200), ("cpu", "CPU %", 80), ("ram", "RAM %", 80),
                                                ("gpu", "GPU %", 80), ("disk", "Disk used %", 100), ("download", "Download", 140), ("upload", "Upload", 140)], height=8)
        self.history.pack(fill="both", expand=True)
        ui.label(history.content, "Up to 3,600 samples in memory. Export before closing to keep the session.", color="muted", size=9).pack(anchor="w", pady=(8, 0))

    def update_live(self, sample, *_):
        rows = list(self.app.controller.monitor.history)[-120:]
        self.metrics["CPU"].update_values(percent(sample.cpu_percent), "Measured system CPU", f"Frequency  {sample.cpu_mhz:.0f} MHz" if sample.cpu_mhz else "Frequency Unavailable", "Read-only sampling", [row.cpu_percent for row in rows])
        self.metrics["RAM"].update_values(percent(sample.ram_percent), format_bytes(sample.ram_total) + " installed", "In use  " + format_bytes(sample.ram_used), "Available  " + format_bytes(sample.ram_available), [row.ram_percent for row in rows])
        self.metrics["GPU"].update_values(percent(sample.gpu_percent), "Temperature " + (f"{sample.gpu_temperature:.0f} °C" if sample.gpu_temperature is not None else "Unavailable"), sample.gpu_name or "Optional GPU provider Unavailable", "VRAM  " + format_bytes(sample.gpu_memory_used), [row.gpu_percent for row in rows])
        self.metrics["Network"].update_values(f"{sample.network_download_rate * 8 / 1e6:.1f} Mbps" if sample.network_download_rate is not None else "Unavailable", "All adapters · download", "↓ " + format_bytes(sample.network_download_rate, rate=True), "↑ " + format_bytes(sample.network_upload_rate, rate=True), [row.network_download_rate * 8 / 1e6 if row.network_download_rate is not None else None for row in rows])
        values = [("Uptime", format_uptime(sample.uptime_seconds)), ("Battery", percent(sample.battery_percent)),
                  ("Battery power", "Plugged in" if sample.battery_plugged is True else "On battery" if sample.battery_plugged is False else "Unavailable"),
                  ("CPU temperature", f"{sample.cpu_temperature:.0f} °C" if sample.cpu_temperature is not None else "Unavailable"),
                  ("GPU temperature", f"{sample.gpu_temperature:.0f} °C" if sample.gpu_temperature is not None else "Unavailable"),
                  ("System drive space used", percent(sample.disk_percent)), ("Disk read activity", format_bytes(sample.disk_read_rate, rate=True)),
                  ("Disk write activity", format_bytes(sample.disk_write_rate, rate=True))]
        self.details.set_rows([(name, (name, value), {"metric": name, "value": value}) for name, value in values])
        # Retaining each snapshot in raw values prevents object-ID reuse while its row exists.
        self.history.set_rows([(str(id(row)), (row.timestamp, percent(row.cpu_percent), percent(row.ram_percent), percent(row.gpu_percent), percent(row.disk_percent),
                                                               format_bytes(row.network_download_rate, rate=True), format_bytes(row.network_upload_rate, rate=True)),
                                                  {"sample": row, "time": row.timestamp, "cpu": row.cpu_percent, "ram": row.ram_percent, "gpu": row.gpu_percent, "disk": row.disk_percent,
                                                   "download": row.network_download_rate, "upload": row.network_upload_rate}) for row in rows])
