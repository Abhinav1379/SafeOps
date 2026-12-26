"""Reference-driven application shell. Workers never call Tk or execute UI code."""
from datetime import datetime
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from safeops.common import format_bytes, format_uptime, json_text
from safeops.diagnostics import windows_version
from safeops.gui.dashboard import Dashboard
from safeops.gui.monitor_panel import MonitorPanel
from safeops.gui.process_panel import ProcessPanel
from safeops.gui.storage_panel import StoragePanel
from safeops.gui.organizer_panel import OrganizerPanel
from safeops.gui.network_panel import NetworkPanel
from safeops.gui.diagnostics_panel import DiagnosticsPanel
from safeops.gui.reports_panel import ReportsPanel
from safeops.gui.history_panel import HistoryPanel
from safeops.gui.settings_panel import SettingsPanel
from safeops.gui.dialogs import ConfirmationDialog, show_operation_result
from safeops.gui.widgets import UI, Icon, set_text
from safeops.gui.rendering import apply_window_style


PAGES = {"Dashboard": (Dashboard, "home"), "Monitor": (MonitorPanel, "chart"), "Processes": (ProcessPanel, "process"),
         "Storage": (StoragePanel, "disk"), "Organizer": (OrganizerPanel, "folder"), "Network": (NetworkPanel, "globe"),
         "Diagnostics": (DiagnosticsPanel, "diagnostics"), "Reports": (ReportsPanel, "reports"), "History": (HistoryPanel, "history"),
         "Settings": (SettingsPanel, "settings")}


class MainWindow:
    def __init__(self, root, controller, *, start_workers=True, reveal=True):
        self.root, self.controller = root, controller
        self.pid = os.getpid()
        self.ui = UI(root, controller.settings.theme)
        self.queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.busy = False
        self.poll_pending = False
        self.consequential = False
        self.closed = False
        self.pages = {}
        self.current_page = "Dashboard"
        self.search_popup = None
        self.search_timer = None
        self.poll_timer = None
        self.poll_thread = None
        self.queue_timer = None
        self.diagnostics_timer = None
        self.start_workers = start_workers
        root.title("SafeOps — System Utility & Diagnostics")
        width = min(1600, root.winfo_screenwidth() - 100)
        height = min(940, root.winfo_screenheight() - 120)
        # The expanded workspace must not inherit the small loading window's position.
        root.geometry(f"{width}x{height}+{max(0, (root.winfo_screenwidth() - width) // 2)}+30")
        root.minsize(min(1200, root.winfo_screenwidth() - 100), min(700, root.winfo_screenheight() - 120))
        root.configure(bg=self.ui.colors["background"])
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.callback_error
        root.bind("<Control-k>", self.focus_search)
        root.bind("<Escape>", lambda _: self.hide_search())
        self.build_shell()
        self.navigate("Dashboard")
        self.set_icon()
        root.update_idletasks()
        if reveal: root.deiconify()
        if start_workers:
            self.start_background()

    def start_background(self, *, initial_diagnostics=True):
        self.start_workers = True
        self.queue_timer = self.root.after(80, self.drain_queue)
        self.poll_timer = self.root.after(150, self.poll)
        if initial_diagnostics:
            self.diagnostics_timer = self.root.after(700, self.run_diagnostics)

    def set_icon(self):
        apply_window_style(self.root, self.ui)

    def build_shell(self):
        ui = self.ui
        self.shell = ui.frame(self.root, color="background")
        self.shell.pack(fill="both", expand=True)
        header = ui.frame(self.shell, color="sidebar", height=61)
        header.pack(fill="x")
        header.pack_propagate(False)
        Icon(header, ui, "shield", 32, "blue").pack(side="left", padx=(23, 10))
        ui.label(header, "SafeOps", size=17, bold=True).pack(side="left")
        ui.label(header, "System Utility & Diagnostics", color="muted", size=10).pack(side="left", padx=18)
        searchbox = ui.frame(header, color="raised", highlightbackground=ui.colors["border"], highlightthickness=1)
        searchbox.pack(side="right", padx=23, pady=11)
        Icon(searchbox, ui, "search", 18).pack(side="left", padx=(10, 5))
        self.search = tk.StringVar()
        self.search_entry = tk.Entry(searchbox, textvariable=self.search, width=43, font=(ui.font, 10), bg=ui.colors["raised"],
                                     fg=ui.colors["muted"], insertbackground=ui.colors["text"], relief="flat", borderwidth=0)
        self.search_entry.pack(side="left", padx=(0, 10), pady=8)
        self.placeholder = "Search utilities, processes, scanned files…"
        self.search.set(self.placeholder)
        self.search_entry.bind("<FocusIn>", self.clear_placeholder)
        self.search_entry.bind("<FocusOut>", self.restore_placeholder)
        self.search_entry.bind("<Return>", lambda _: self.choose_search())
        self.search_entry.bind("<Down>", self.focus_results)
        self.search_trace = self.search.trace_add("write", lambda *_: self.schedule_search())
        tk.Frame(self.shell, bg=ui.colors["border"], height=1).pack(fill="x")
        main = ui.frame(self.shell, color="background")
        main.pack(fill="both", expand=True)
        sidebar = ui.frame(main, color="sidebar", width=210)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        self.nav = {}
        for name, (_, icon) in PAGES.items():
            button = ui.frame(sidebar, color="sidebar", cursor="hand2", height=43, takefocus=1)
            button.pack(fill="x", padx=9, pady=(14 if name == "Dashboard" else 2, 2))
            button.pack_propagate(False)
            indicator = tk.Frame(button, bg=ui.colors["sidebar"], width=3)
            indicator.pack(side="left", fill="y")
            image = Icon(button, ui, icon, 21)
            image.pack(side="left", padx=(13, 14))
            label = ui.label(button, name, size=11, color="muted", cursor="hand2")
            label.pack(side="left")
            for widget in (button, image, label):
                widget.bind("<Button-1>", lambda _, page=name: self.navigate(page))
                widget.bind("<Return>", lambda _, page=name: self.navigate(page))
                widget.bind("<space>", lambda _, page=name: self.navigate(page))
            self.nav[name] = button, indicator, image, label
        foot = ui.frame(sidebar, color="sidebar")
        foot.pack(side="bottom", fill="x", padx=15, pady=18)
        protection = ui.frame(foot, color="sidebar", highlightbackground=ui.colors["border"], highlightthickness=1)
        protection.pack(fill="x", pady=(0, 15))
        ui.label(protection, "●  Read-only by default", color="green", size=9).pack(padx=11, pady=10)
        version = windows_version()
        self.os_label = ui.label(foot, f"{version['name']}\nBuild {version['build']}", color="muted", size=9, justify="left")
        self.os_label.pack(anchor="w", padx=8)
        uptime = ui.frame(foot, color="sidebar")
        uptime.pack(anchor="w", padx=8, pady=(12, 0))
        Icon(uptime, ui, "clock", 12, "muted").pack(side="left", padx=(0, 6))
        self.uptime_label = ui.label(uptime, "Uptime Unavailable", color="muted", size=9)
        self.uptime_label.pack(side="left")
        region = ui.frame(main, color="background")
        region.pack(side="left", fill="both", expand=True, padx=16, pady=(15, 10))
        self.content = ui.frame(region, color="background")
        footer = ui.frame(region, color="background")
        footer.pack(side="bottom", fill="x", pady=(7, 0))
        self.content.pack(fill="both", expand=True)
        self.status_var = tk.StringVar(value="Read-only by default · All consequential operations require preview and explicit confirmation.")
        self.status_label = ui.label(footer, textvariable=self.status_var, color="muted", size=8)
        self.status_label.pack(side="left", fill="x", expand=True)
        self.alert_label = ui.label(footer, "No measured resource alerts", color="green", size=8)
        self.alert_label.pack(side="right")

    def navigate(self, name):
        self.hide_search()
        previous = self.current_page
        visible = self.pages.get(previous)
        if name not in self.pages:
            cls, _ = PAGES[name]
            self.pages[name] = cls(self.content, self)
        if visible is not self.pages[name]:
            if visible is not None: visible.pack_forget()
            self.pages[name].pack(fill="both", expand=True)
        self.current_page = name
        for page, (button, bar, image, label) in self.nav.items():
            if page not in {previous, name}: continue
            active = page == name
            color = self.ui.colors["active" if active else "sidebar"]
            button.configure(bg=color); bar.configure(bg=self.ui.colors["blue"] if active else color)
            image.configure(bg=color); label.configure(bg=color, fg=self.ui.colors["text" if active else "muted"], font=(self.ui.font, 11, "bold" if active else "normal"))
        sample = self.controller.latest_sample
        if sample and hasattr(self.pages[name], "update_live"):
            self.pages[name].update_live(sample, self.controller.process_rows, self.controller.drive_rows)
        if name == "History": self.pages[name].refresh()

    def page_header(self, parent, title, description):
        frame = self.ui.frame(parent, color="background")
        frame.pack(fill="x", pady=(2, 17))
        self.ui.label(frame, title, size=22, bold=True).pack(anchor="w")
        self.ui.label(frame, description, color="muted", size=10, wraplength=1050, justify="left").pack(anchor="w", pady=(6, 0))

    def notice(self, text):
        messagebox.showinfo("SafeOps", str(text), parent=self.root)

    def callback_error(self, kind, error, traceback):
        self.status("A view could not update: " + str(error))
        messagebox.showerror("SafeOps — View error", str(error), parent=self.root)

    def status(self, text):
        self.status_var.set(str(text))

    def progress(self, text):
        self.queue.put(("progress", str(text)))

    def job(self, label, work, success, *, cancellable=False, consequential=False):
        if self.busy:
            self.notice("A task is still running. Wait for its report or cancel a read-only scan.")
            return
        self.busy, self.consequential = True, consequential
        self.cancel_event.clear()
        self.cancellable = cancellable
        self.status(label + "…")

        def worker():
            try:
                result = work()
                self.queue.put(("job_done", success, result))
            except Exception as exc:
                self.queue.put(("job_error", str(exc)))

        threading.Thread(target=worker, daemon=True, name="safeops-task").start()

    def drain_queue(self):
        if self.closed: return
        # Schedule first: one failed UI callback must not stop future sampling.
        self.queue_timer = self.root.after(80, self.drain_queue)
        for _ in range(100):
            try: event = self.queue.get_nowait()
            except queue.Empty: break
            if event[0] == "progress":
                self.status(event[1])
            elif event[0] == "job_done":
                self.busy, self.consequential = False, False
                self.status("Task completed. Results are available in the current view and local history.")
                event[1](event[2])
            elif event[0] == "job_error":
                self.busy, self.consequential = False, False
                self.status("Operation stopped: " + event[1])
                self.notice(event[1])
            elif event[0] == "poll_done":
                self.poll_pending = False
                sample, processes, drives = event[1]
                self.update_live(sample, processes, drives)
            elif event[0] == "poll_error":
                self.poll_pending = False
                self.status("Read-only monitoring provider error: " + event[1])

    def poll(self):
        if self.closed: return
        if not self.poll_pending:
            self.poll_pending = True

            def worker():
                try: self.queue.put(("poll_done", self.controller.poll()))
                except Exception as exc: self.queue.put(("poll_error", str(exc)))

            self.poll_thread = threading.Thread(target=worker, daemon=True, name="safeops-monitor")
            self.poll_thread.start()
        self.poll_timer = self.root.after(self.controller.settings.refresh_seconds * 1000, self.poll)

    def update_live(self, sample, processes, drives):
        self.uptime_label.configure(text="Uptime " + format_uptime(sample.uptime_seconds))
        # Refresh the visible page; hidden heavyweight tables do not churn.
        dashboard = self.pages.get("Dashboard")
        current = self.pages.get(self.current_page)
        if dashboard is current:
            dashboard.update_live(sample, processes, drives)
        if current is not dashboard and hasattr(current, "update_live"):
            current.update_live(sample, processes, drives)
        alerts, new = self.controller.alerts.evaluate(sample, self.controller.settings)
        self.alert_label.configure(text=f"{len(alerts)} resource alerts" if alerts else "No measured resource alerts",
                                   fg=self.ui.colors["amber" if alerts else "green"])
        if dashboard:
            dashboard.subtitle.configure(text=alerts[0] if alerts else "Live measurements. Every consequential action needs your approval.",
                                         fg=self.ui.colors["amber" if alerts else "muted"])
        if new and self.controller.settings.alert_notifications:
            self.toast("Resource alert", "\n".join(new))

    def toast(self, title, text):
        window = tk.Toplevel(self.root)
        window.title("SafeOps · " + title)
        window.transient(self.root)
        window.configure(bg=self.ui.colors["panel"])
        window.resizable(False, False)
        self.ui.label(window, title, size=12, bold=True, color="amber").pack(anchor="w", padx=20, pady=(15, 6))
        self.ui.label(window, text, color="muted", justify="left").pack(anchor="w", padx=20, pady=(0, 15))
        window.after(6500, window.destroy)

    def cancel_scan(self):
        if self.busy and getattr(self, "cancellable", False) and not self.consequential:
            self.cancel_event.set()
            self.status("Stopping read-only scan; partial results will be clearly marked.")

    def run_diagnostics(self):
        self.job("Reading Windows inventory and diagnostics", self.controller.run_diagnostics, self.render_diagnostics)

    def render_diagnostics(self, inventory):
        if "Dashboard" in self.pages: self.pages["Dashboard"].update_inventory(inventory)
        if "Diagnostics" in self.pages: self.pages["Diagnostics"].render(inventory)
        self.os_label.configure(text=f"{inventory['os']['name']}\nBuild {inventory['os']['build']}")
        self.refresh_history()

    def refresh_history(self):
        if "Dashboard" in self.pages: self.pages["Dashboard"].refresh_history()
        if "History" in self.pages: self.pages["History"].refresh()

    def confirm_and_execute(self, plan):
        # Hashing and provider checks stay off the UI thread.
        self.job("Validating the complete operation preview", lambda: self.controller.validator.validate(plan, self.controller.processes), self.ask_confirmation)

    def ask_confirmation(self, plan):
        dialog = ConfirmationDialog(self, plan)
        self.root.wait_window(dialog)
        if dialog.result is not True:
            self.status("Preview cancelled. No external changes were made.")
            return

        def execute():
            # The affirmative modal result is bound to this captured plan only.
            token = self.controller.authorize(plan, lambda _: dialog.result)
            return self.controller.execute_approved(plan, token)

        self.job("Executing the approved batch and verifying results", execute, self.operation_finished, consequential=True)

    def operation_finished(self, result):
        self.refresh_history()
        if "Organizer" in self.pages: self.pages["Organizer"].operation_finished(result)
        show_operation_result(self, result)

    def focus_search(self, _=None):
        self.search_entry.focus_set()
        self.clear_placeholder()
        return "break"

    def clear_placeholder(self, _=None):
        if self.search.get() == self.placeholder: self.search.set("")
        self.search_entry.configure(fg=self.ui.colors["text"])

    def restore_placeholder(self, _=None):
        if not self.search.get():
            self.search.set(self.placeholder)
            self.search_entry.configure(fg=self.ui.colors["muted"])

    def schedule_search(self):
        if self.closed: return
        if self.search_timer: self.root.after_cancel(self.search_timer)
        self.search_timer = self.root.after(140, self.show_search)

    def hide_search(self):
        if self.search_popup:
            self.search_popup.destroy()
            self.search_popup = None

    def show_search(self):
        if self.search_timer:
            self.root.after_cancel(self.search_timer)
        self.search_timer = None
        if self.closed: return
        self.hide_search()
        query = self.search.get().strip().casefold()
        if not query or self.search.get() == self.placeholder: return
        results = []
        for name in PAGES:
            if query in name.casefold(): results.append(("Utility  ·  " + name, "page", name))
        if any(query in word for word in ("startup", "events", "windows")):
            results.append(("Utility  ·  Startup & Windows diagnostics", "page", "Diagnostics"))
        if query in "duplicates": results.append(("Utility  ·  Duplicate detection", "page", "Storage"))
        for process in self.controller.process_rows:
            if query in process.name.casefold() or query == str(process.pid):
                results.append((f"Process  ·  {process.name}  ·  PID {process.pid}", "process", process.pid))
                if len(results) >= 10: break
        if self.controller.scan and len(results) < 10:
            for file in self.controller.scan.files:
                if query in Path(file.path).name.casefold():
                    results.append(("Scanned file  ·  " + Path(file.path).name, "file", file.path))
                    if len(results) >= 10: break
        self.search_results = results
        popup = self.ui.frame(self.shell, color="raised", highlightbackground=self.ui.colors["border"], highlightthickness=1)
        self.search_popup = popup
        popup.place(relx=1, x=-23, y=57, anchor="ne", width=480)
        self.result_list = tk.Listbox(popup, height=max(1, len(results)), bg=self.ui.colors["raised"], fg=self.ui.colors["text"],
                                     selectbackground=self.ui.colors["active"], selectforeground=self.ui.colors["text"], font=(self.ui.font, 10),
                                     relief="flat", highlightthickness=0, activestyle="none", exportselection=False)
        self.result_list.pack(fill="both", expand=True, padx=7, pady=7)
        for label, _, _ in results: self.result_list.insert("end", label)
        if not results: self.result_list.insert("end", "No matching utility, discovered process or scanned file")
        self.result_list.selection_set(0)
        self.result_list.bind("<ButtonRelease-1>", lambda _: self.choose_search())
        self.result_list.bind("<Return>", lambda _: self.choose_search())
        self.result_list.bind("<Escape>", lambda _: self.hide_search())

    def focus_results(self, _):
        if self.search_popup: self.result_list.focus_set()
        return "break"

    def choose_search(self):
        if not self.search_popup: self.show_search()
        if not getattr(self, "search_results", None): return
        index = self.result_list.curselection()
        _, kind, value = self.search_results[index[0] if index else 0]
        self.hide_search()
        if kind == "page": self.navigate(value)
        elif kind == "process":
            self.navigate("Processes")
            self.pages["Processes"].search.set(str(value))
            self.pages["Processes"].inspect(value)
        else:
            self.navigate("Storage")
            file = next((file for file in self.controller.scan.files if file.path == value), None)
            if file: self.notice(f"{file.path}\nSize: {format_bytes(file.size)}\nExtension: {file.extension}\nThis is read-only scan data.")

    def rebuild_theme(self):
        page = self.current_page
        self.hide_search()
        self.search.trace_remove("write", self.search_trace)
        self.shell.destroy()
        self.pages = {}
        self.ui = UI(self.root, self.controller.settings.theme)
        self.build_shell()
        self.navigate(page)
        self.set_icon()

    def close(self, *, destroy_root=True):
        if self.closed: return
        if self.consequential:
            self.status("An approved operation is executing. Keep SafeOps open until verification and reporting finish.")
            return
        self.closed = True
        self.cancel_event.set()
        self.search.trace_remove("write", self.search_trace)
        for timer in (self.poll_timer, self.queue_timer, self.search_timer, self.diagnostics_timer):
            if timer:
                try: self.root.after_cancel(timer)
                except tk.TclError: pass
        if self.poll_thread is not None and self.poll_thread.is_alive():
            # Finish provider cleanup off the UI thread, including undrained poll results.
            def finish_monitor():
                self.poll_thread.join()
                self.controller.close()
            threading.Thread(target=finish_monitor, daemon=True, name='safeops-close').start()
        else:
            self.controller.close()
        if destroy_root:
            self.root.destroy()
        else:
            self.shell.destroy()
