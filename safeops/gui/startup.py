"""Brief loading view; native widgets appear only after a complete layout pass."""
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

from safeops.controller import Controller
from safeops.config import ConfigStore
from safeops.gui.widgets import UI, Shield
from safeops.gui.rendering import apply_window_style


class StartupScreen:
    MINIMUM_SECONDS = 2.4
    PROVIDER_TIMEOUT_SECONDS = 12

    def __init__(self, root, data_dir, *, controller_factory=Controller, start_worker=True, clock=time.monotonic):
        self.root, self.data_dir, self.clock = root, data_dir, clock
        self.started = clock()
        self.queue = queue.Queue()
        self.controller = None
        self.app = None
        self.done = set()
        self.errors = []
        self.closed = False
        self.timer = None
        self.ui = UI(root, ConfigStore(data_dir).load().theme)
        root.title("SafeOps")
        width, height = 580, 440
        root.geometry(f"{width}x{height}+{max(0, (root.winfo_screenwidth() - width) // 2)}+{max(0, (root.winfo_screenheight() - height) // 2)}")
        root.configure(bg=self.ui.colors["background"])
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.frame = self.ui.frame(root, color="background")
        self.frame.pack(fill="both", expand=True)
        Shield(self.frame, self.ui, 142).pack(pady=(25, 6))
        self.ui.label(self.frame, "SafeOps", size=28, bold=True).pack()
        self.ui.label(self.frame, "System Utility & Diagnostics", size=11, color="muted").pack(pady=(4, 20))
        self.status = self.ui.label(self.frame, "Preparing your local workspace…", size=11, color="muted", wraplength=520, justify="center")
        self.status.pack()
        self.progress = ttk.Progressbar(self.frame, mode="determinate", maximum=3, length=320)
        self.progress.pack(pady=16)
        self.ui.label(self.frame, "Read-only by default. Your approval is always required for changes.", size=9, color="green").pack(pady=(2, 15))
        root.update_idletasks()
        apply_window_style(root, self.ui)
        root.deiconify()
        if start_worker:
            threading.Thread(target=self.load, args=(controller_factory,), daemon=True, name="safeops-startup").start()
        self.timer = root.after(50, self.drain)

    def load(self, factory):
        try:
            controller = factory(self.data_dir)
            self.queue.put(("controller", controller))
        except Exception as exc:
            self.queue.put(("fatal", str(exc)))
            return

        def read_monitor():
            try:
                controller.poll()
                time.sleep(0.35)  # Establish real CPU and byte-counter rates.
                self.queue.put(("monitor", controller.poll()))
            except Exception as exc:
                self.queue.put(("monitor_error", str(exc)))

        def read_inventory():
            try:
                self.queue.put(("inventory", controller.run_diagnostics()))
            except Exception as exc:
                self.queue.put(("inventory_error", str(exc)))

        for name, work in (("monitor", read_monitor), ("inventory", read_inventory)):
            threading.Thread(target=work, daemon=True, name="safeops-startup-" + name).start()

    def drain(self):
        self.timer = None
        if self.closed: return
        if self.app is not None and self.app.closed:
            self.closed = True
            return
        while True:
            try: kind, value = self.queue.get_nowait()
            except queue.Empty: break
            if kind == "fatal":
                messagebox.showerror("SafeOps could not start", value, parent=self.root)
                self.close()
                return
            if kind == "controller":
                self.controller = value
            else:
                self.done.add(kind.split("_", 1)[0])
                if kind.endswith("_error"):
                    self.errors.append(value)
                    if self.app is not None and not self.app.closed:
                        self.app.status("Read-only provider unavailable: " + value)
                elif self.app is not None and not self.app.closed:
                    if kind == "monitor": self.app.update_live(*value)
                    elif kind == "inventory": self.app.render_diagnostics(value)
        if self.app is None:
            self.progress["value"] = len(self.done) + (self.controller is not None)
            self.status.configure(text="Reading measurements and Windows diagnostics…" if not self.done else
                                  "Finishing the read-only checks…" if len(self.done) < 2 else "Your workspace is ready")
            elapsed = self.clock() - self.started
            if self.controller is not None and elapsed >= self.MINIMUM_SECONDS and (
                    len(self.done) == 2 or elapsed >= self.PROVIDER_TIMEOUT_SECONDS):
                self.reveal()
        if self.app is None or len(self.done) < 2:
            self.timer = self.root.after(80, self.drain)

    def reveal(self):
        from safeops.gui.main_window import MainWindow
        self.root.withdraw()
        self.frame.destroy()
        # Stay hidden until all initial labels, charts and geometry are ready.
        self.app = MainWindow(self.root, self.controller, start_workers=False, reveal=False)
        if self.controller.inventory is not None:
            self.app.render_diagnostics(self.controller.inventory)
        if self.controller.latest_sample is not None:
            self.app.update_live(self.controller.latest_sample, self.controller.process_rows, self.controller.drive_rows)
        if self.errors:
            self.app.status("Some read-only providers are unavailable: " + "; ".join(self.errors))
        elif len(self.done) < 2:
            self.app.status("Optional read-only providers are still loading; unavailable values will update when ready.")
        self.root.update_idletasks()
        self.root.deiconify()
        self.app.start_background(initial_diagnostics=False)

    def close(self):
        self.closed = True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        self.root.destroy()
