"""Reference composition: hero, five metrics, three panels, safety footer."""
from datetime import datetime
import tkinter as tk

from safeops.common import format_bytes, format_uptime
from safeops.gui.widgets import Card, Icon, MetricCard, ScrollPage, Shield, Table


def percent(value):
    return f"{value:.0f}%" if value is not None else "Unavailable"


class Dashboard(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, ui)
        body = self.body
        hero = Card(body, ui, padding=16)
        hero.pack(fill="x", pady=(0, 11))
        hero.content.columnconfigure(1, weight=1)
        Shield(hero.content, ui, 154).grid(row=0, column=0, rowspan=3, padx=(3, 25))
        center = ui.frame(hero.content)
        center.grid(row=0, column=1, sticky="nsew", padx=(0, 20))
        hour = datetime.now().hour
        greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
        ui.label(center, greeting, color="muted").pack(anchor="w", pady=(4, 6))
        headline = ui.frame(center)
        headline.pack(fill="x")
        self.headline = ui.label(headline, "Your system, at a glance", size=21, bold=True)
        self.headline.pack(side="left")
        badge = ui.frame(headline, color="raised", highlightbackground=ui.colors["border"], highlightthickness=1)
        badge.pack(side="left", padx=(14, 0))
        Icon(badge, ui, "check", 19, "green").pack(side="left", padx=(6, 2), pady=4)
        ui.label(badge, "READ ONLY", size=9, color="green", bold=True).pack(side="left", padx=(0, 9))
        self.subtitle = ui.label(center, "Live measurements. Every consequential action needs your approval.", color="muted")
        self.subtitle.pack(anchor="w", pady=(8, 13))
        tk.Frame(center, bg=ui.colors["border"], height=1).pack(fill="x")
        specs = ui.frame(center)
        specs.pack(fill="x", pady=(10, 0))
        self.specs = []
        for index, (icon, text) in enumerate((("home", "Windows\nBuild Unavailable"), ("cpu", "CPU\nUnavailable"),
                                              ("ram", "Memory\nUnavailable"), ("gpu", "Graphics\nUnavailable"))):
            block = ui.frame(specs)
            block.pack(side="left", fill="x", expand=True, padx=(0, 12))
            Icon(block, ui, icon, 22, "blue" if index < 2 else "muted").pack(side="left", padx=(0, 9))
            label = ui.label(block, text, size=9, color="muted", justify="left")
            label.pack(side="left")
            self.specs.append(label)
        right = ui.frame(hero.content)
        right.grid(row=0, column=2, sticky="ne", pady=(9, 0))
        scanline = ui.frame(right)
        scanline.pack(anchor="e", pady=(0, 23))
        Icon(scanline, ui, "clock", 19, "green").pack(side="left", padx=(0, 9))
        self.last_scan = ui.label(scanline, "Last diagnostics\nNot run this session", size=9, color="muted", justify="left")
        self.last_scan.pack(side="left")
        ui.button(right, "Run Full Diagnostics", app.run_diagnostics, primary=True).pack(anchor="e")

        metrics = ui.frame(body, color="background")
        metrics.pack(fill="x", pady=(0, 11))
        self.metrics = {}
        for index, (name, icon, color) in enumerate((("CPU", "cpu", "blue"), ("RAM", "ram", "purple"),
                                                  ("GPU", "gpu", "green"), ("Disk", "disk", "amber"), ("Network", "wifi", "network"))):
            metrics.columnconfigure(index, weight=1, uniform="metrics")
            card = MetricCard(metrics, ui, name, icon, color)
            card.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 5, 0 if index == 4 else 5))
            self.metrics[name] = card

        middle = ui.frame(body, color="background")
        middle.pack(fill="both", expand=True, pady=(0, 11))
        for i in range(3): middle.columnconfigure(i, weight=1, uniform="middle")
        activity = Card(middle, ui, "Recent Activity", "clock", lambda: app.navigate("History"))
        activity.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.activity_box = activity.content
        processes = Card(middle, ui, "Top Processes", "list", lambda: app.navigate("Processes"))
        processes.grid(row=0, column=1, sticky="nsew", padx=6)
        self.process_table = Table(processes.content, ui, [("name", "Name", 155), ("cpu", "CPU", 60),
                                                           ("memory", "Memory", 75), ("status", "Status", 75)], height=5, scrollbars=False)
        self.process_table.pack(fill="both", expand=True)
        self.process_table.tree.bind("<Double-1>", lambda _: app.navigate("Processes"))
        storage = Card(middle, ui, "Storage Overview", "disk", lambda: app.navigate("Storage"))
        storage.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        self.drive_box = storage.content
        self.drive_widgets = {}

        bottom = ui.frame(body, color="background")
        bottom.pack(fill="x")
        bottom.columnconfigure(0, weight=37); bottom.columnconfigure(1, weight=63)
        health = Card(bottom, ui, "System Status", "activity")
        health.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.health_labels = {}
        for index, name in enumerate(("CPU load", "Memory", "Disk space", "Temperature", "Windows integrity", "Update status", "Drive health", "Network")):
            row, col = index % 4, index // 4
            frame = ui.frame(health.content)
            frame.grid(row=row, column=col, sticky="ew", padx=(0, 16 if col == 0 else 0), pady=2)
            label = ui.label(frame, "•", color="muted", size=9)
            label.pack(side="left", padx=(0, 7))
            ui.label(frame, name, size=9).pack(side="left")
            value = ui.label(frame, "Unavailable", size=9, color="muted")
            value.pack(side="right", padx=(8, 0))
            self.health_labels[name] = (label, value)
        for col in range(2): health.content.columnconfigure(col, weight=1)
        workflow = Card(bottom, ui, "Operation Safety Workflow", "shield")
        workflow.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        for index, (title, icon, text) in enumerate((("Preview", "file", "Review every proposed\nchange before proceeding."),
                                                   ("Confirm", "check", "Approve this exact batch\nimmediately before execution."),
                                                   ("Execute & verify", "play", "Check each result and\nkeep an operation report."))):
            step = ui.frame(workflow.content, color="raised", highlightbackground=ui.colors["border"], highlightthickness=1)
            step.pack(side="left", fill="both", expand=True, padx=(0 if index == 0 else 10, 0))
            ui.label(step, str(index + 1), color="blue", size=13, bold=True).pack(side="left", padx=(10, 9))
            Icon(step, ui, icon, 24, "blue").pack(side="left", padx=(0, 8))
            textblock = ui.frame(step, color="raised")
            textblock.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=11)
            ui.label(textblock, title, size=10, bold=True).pack(anchor="w")
            ui.label(textblock, text, color="muted", size=8, justify="left").pack(anchor="w", pady=(4, 0))
        self.refresh_history()
        if self.app.controller.inventory is not None:
            self.update_inventory(self.app.controller.inventory)

    def refresh_history(self):
        ui = self.ui
        for widget in self.activity_box.winfo_children(): widget.destroy()
        rows = self.app.controller.history.list(4)
        if not rows:
            ui.label(self.activity_box, "Your activity starts here", size=11, bold=True).pack(anchor="w", pady=(30, 5))
            ui.label(self.activity_box, "Run a read-only scan or export a report.\nResults will appear in your local history.",
                     color="muted", size=9, justify="left").pack(anchor="w")
        for index, row in enumerate(rows):
            frame = ui.frame(self.activity_box)
            frame.pack(fill="x", pady=4)
            Icon(frame, ui, "check" if row["success"] else "file", 21, "green" if row["success"] else "amber").pack(side="left", padx=(0, 13))
            text = ui.frame(frame)
            text.pack(side="left", fill="x", expand=True)
            ui.label(text, row["operation"], size=9).pack(anchor="w")
            ui.label(text, row["result"][:65], size=8, color="muted").pack(anchor="w", pady=(2, 0))
            try:
                when = datetime.fromisoformat(row["timestamp"]).astimezone().strftime("%I:%M %p")
            except ValueError:
                when = ""
            ui.label(frame, when, size=8, color="muted").pack(side="right")
            if index < len(rows) - 1: tk.Frame(self.activity_box, bg=ui.colors["border"], height=1).pack(fill="x")

    def update_live(self, sample, processes, drives):
        history = list(self.app.controller.monitor.history)[-60:]
        self.metrics["CPU"].update_values(percent(sample.cpu_percent), f"{sample.cpu_mhz / 1000:.2f} GHz" if sample.cpu_mhz else "Frequency Unavailable",
                                            ((self.app.controller.inventory or {}).get("cpu") or "CPU information loading")[:40],
                                            f"{(self.app.controller.inventory or {}).get('physical_cores') or '—'} cores / "
                                            f"{(self.app.controller.inventory or {}).get('logical_cores') or '—'} threads", [row.cpu_percent for row in history])
        self.metrics["RAM"].update_values(percent(sample.ram_percent), f"{format_bytes(sample.ram_used)} / {format_bytes(sample.ram_total)}",
                                            f"In use  {format_bytes(sample.ram_used)}", f"Available  {format_bytes(sample.ram_available)}", [row.ram_percent for row in history])
        self.metrics["GPU"].update_values(percent(sample.gpu_percent), f"{sample.gpu_temperature:.0f} °C" if sample.gpu_temperature is not None else "Temperature Unavailable",
                                            sample.gpu_name or "Live GPU provider Unavailable", f"VRAM  {format_bytes(sample.gpu_memory_used)}", [row.gpu_percent for row in history])
        self.metrics["Disk"].update_values(percent(sample.disk_percent), f"{format_bytes(sample.disk_used)} / {format_bytes(sample.disk_total)}",
                                             f"Read  {format_bytes(sample.disk_read_rate, rate=True)}", f"Write  {format_bytes(sample.disk_write_rate, rate=True)}", [row.disk_percent for row in history])
        rate = None if sample.network_download_rate is None else sample.network_download_rate + (sample.network_upload_rate or 0)
        self.metrics["Network"].update_values(f"{rate * 8 / 1000000:.1f} Mbps" if rate is not None else "Unavailable", "All adapters · measured throughput",
                                                f"↓  {format_bytes(sample.network_download_rate, rate=True)}", f"↑  {format_bytes(sample.network_upload_rate, rate=True)}",
                                                [None if row.network_download_rate is None else row.network_download_rate * 8 / 1000000 for row in history])
        top = sorted((process for process in processes if process.pid != 0), key=lambda process: (process.cpu_percent or 0, process.memory_bytes or 0), reverse=True)[:5]
        self.process_table.set_rows([(process.pid, (process.name, f"{process.cpu_percent:.1f}%" if process.cpu_percent is not None else "—",
                                                      format_bytes(process.memory_bytes), process.status or "Unavailable"),
                                           {"name": process.name, "cpu": process.cpu_percent, "memory": process.memory_bytes, "status": process.status or ""}) for process in top])
        if set(self.drive_widgets) != {drive["mountpoint"] for drive in drives[:3]}:
            for widget in self.drive_box.winfo_children(): widget.destroy()
            self.drive_widgets = {}
            for drive in drives[:3]:
                from tkinter import ttk
                frame = self.ui.frame(self.drive_box)
                frame.pack(fill="x", pady=10)
                Icon(frame, self.ui, "disk", 26).pack(side="left", padx=(0, 12))
                info = self.ui.frame(frame)
                info.pack(side="left", fill="x", expand=True)
                label = self.ui.label(info, "", size=9, bold=True)
                label.pack(fill="x")
                progress = ttk.Progressbar(info, maximum=100)
                progress.pack(fill="x", pady=6)
                detail = self.ui.label(info, "", size=8, color="muted")
                detail.pack(fill="x")
                self.drive_widgets[drive["mountpoint"]] = label, progress, detail
        for drive in drives[:3]:
            label, progress, detail = self.drive_widgets[drive["mountpoint"]]
            label.configure(text=f"Local Disk ({drive['mountpoint'].rstrip(chr(92) + '/')})")
            progress["value"] = drive["percent"] or 0
            detail.configure(text=f"{format_bytes(drive['free'])} free of {format_bytes(drive['total'])}    ·    {percent(drive['percent'])} used")
        thresholds = self.app.controller.settings
        for name, value, limit in (("CPU load", sample.cpu_percent, thresholds.cpu_threshold), ("Memory", sample.ram_percent, thresholds.ram_threshold),
                                   ("Disk space", sample.disk_percent, thresholds.disk_threshold),
                                   ("Temperature", sample.cpu_temperature or sample.gpu_temperature, thresholds.temperature_threshold)):
            dot, label = self.health_labels[name]
            state = "Unavailable" if value is None else "Within limit" if value < limit else "Above limit"
            color = "muted" if value is None else "green" if value < limit else "amber"
            dot.configure(fg=self.ui.colors[color]); label.configure(text=state, fg=self.ui.colors[color])
        network_info = self.app.controller.network_info
        if network_info is not None:
            state = any(adapter["state"] == "Up" for adapter in network_info["adapters"])
            dot, label = self.health_labels["Network"]
            label.configure(text="Adapter up" if state else "No adapter up", fg=self.ui.colors["green" if state else "amber"])
            dot.configure(fg=self.ui.colors["green" if state else "amber"])

    def update_inventory(self, inventory):
        os_info = inventory["os"]
        self.specs[0].configure(text=f"{os_info['name']} {os_info.get('edition') or ''}\nBuild {os_info['build']}")
        cpu = inventory.get("cpu") or "Unavailable"
        self.specs[1].configure(text=cpu[:30] + ("…" if len(cpu) > 30 else "") + "\n" + f"{inventory.get('physical_cores') or '—'} cores / {inventory.get('logical_cores') or '—'} threads")
        self.specs[2].configure(text=f"{format_bytes(inventory['ram_total'])}\nInstalled memory")
        gpu_names = [gpu.get("Name") or "Unavailable" for gpu in inventory["gpu"]]
        gpu = gpu_names[0] if gpu_names else "Unavailable"
        self.specs[3].configure(text=gpu[:30] + ("…" if len(gpu) > 30 else "") + "\nGraphics inventory")
        self.last_scan.configure(text="Last diagnostics\n" + datetime.fromisoformat(inventory["timestamp"]).astimezone().strftime("Today, %I:%M %p"))
