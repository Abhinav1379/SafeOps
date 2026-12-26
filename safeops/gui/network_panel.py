"""Adapter inspection with user-initiated DNS and TCP diagnostics."""
import tkinter as tk
from tkinter import ttk

from safeops.common import format_bytes, json_text
from safeops.gui.widgets import Card, Table, ScrollPage, set_text


class NetworkPanel(ScrollPage):
    def __init__(self, parent, app):
        self.app, self.ui = app, app.ui
        ui = self.ui
        super().__init__(parent, ui)
        app.page_header(self.body, "Network Diagnostics", "Inspect adapters locally. Probes run only when initiated and do not change network configuration.")
        adapters = Card(self.body, ui, "Network Adapters", "network", self.refresh, "Refresh adapters  ↻")
        adapters.pack(fill="both", expand=True, pady=(0, 12))
        self.table = Table(adapters.content, ui, [("name", "Adapter", 220), ("state", "State", 80), ("ip", "IP addresses", 300),
                                                 ("gateway", "Gateway", 170), ("dns", "DNS servers", 220), ("speed", "Link speed", 110)], height=7)
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<<TreeviewSelect>>", lambda _: self.show_adapter())
        self.adapter_details = ui.text(adapters.content, height=5)
        self.adapter_details.pack(fill="x", pady=(10, 0))
        set_text(self.adapter_details, "Refresh adapters, then select one to view counters, IPs, gateway and DNS information.")
        probe = Card(self.body, ui, "Connectivity & DNS", "wifi")
        probe.pack(fill="x")
        row = ui.frame(probe.content)
        row.pack(fill="x", pady=(0, 10))
        ui.label(row, "Host", color="muted").pack(side="left", padx=(0, 10))
        self.host = tk.StringVar(value="example.com")
        ttk.Entry(row, textvariable=self.host, width=34).pack(side="left", padx=(0, 12))
        ui.label(row, "TCP port", color="muted").pack(side="left", padx=(0, 8))
        self.port = tk.StringVar(value="443")
        ttk.Entry(row, textvariable=self.port, width=7).pack(side="left", padx=(0, 12))
        ui.button(row, "Resolve DNS", lambda: self.probe(True)).pack(side="left", padx=(0, 8))
        ui.button(row, "Test connectivity", lambda: self.probe(False), primary=True).pack(side="left")
        ui.label(probe.content, "A probe sends DNS queries and/or opens at most two TCP connections. TCP handshake latency is distinct from ICMP ping.",
                 color="muted", size=9).pack(anchor="w", pady=(0, 10))
        self.output = ui.text(probe.content, height=9)
        self.output.pack(fill="x")
        set_text(self.output, "No probe has been run. Network settings are never modified.")
        self.adapters = {}
        if app.controller.network_info: self.render(app.controller.network_info)
        if app.controller.probe: self.render_probe(app.controller.probe)

    def refresh(self):
        self.app.job("Inspecting network adapters", self.app.controller.inspect_network, self.render)

    def render(self, result):
        self.adapters = {row["name"]: row for row in result["adapters"]}
        self.table.set_rows([(row["name"], (row["name"], row["state"], ", ".join(row["ip_addresses"]) or "Unavailable",
                                           ", ".join(row["gateway"] or []) or "Unavailable", ", ".join(row["dns_servers"] or []) or "Unavailable",
                                           f"{row['speed_mbps']} Mbps" if row["speed_mbps"] is not None else "Unavailable"),
                              {"name": row["name"], "state": row["state"], "ip": ", ".join(row["ip_addresses"]),
                               "gateway": ", ".join(row["gateway"] or []), "dns": ", ".join(row["dns_servers"] or []), "speed": row["speed_mbps"]}) for row in result["adapters"]])
        set_text(self.adapter_details, json_text({"connection_states": result["connection_states"], "warnings": result["errors"]}))
        self.app.refresh_history()

    def show_adapter(self):
        selected = self.table.tree.selection()
        if selected: set_text(self.adapter_details, json_text(self.adapters[selected[0]]))

    def probe(self, dns_only):
        host = self.host.get()
        try:
            port = int(self.port.get())
        except ValueError:
            self.app.notice("Enter a numeric TCP port.")
            return
        self.app.job("Resolving DNS" if dns_only else "Testing TCP connectivity", lambda: self.app.controller.run_probe(host, port, dns_only), self.render_probe)

    def render_probe(self, result):
        set_text(self.output, json_text(result))
        self.app.refresh_history()
