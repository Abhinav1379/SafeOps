"""Shared cards, vector icons, charts and sortable accessible native tables."""
import math
import tkinter as tk
from tkinter import ttk
from PIL import ImageTk

from safeops.common import format_bytes
from safeops.gui.rendering import Painter, SmoothLabel, SmoothTreeview, SCALE, text_bitmap


DARK = {"background": "#050505", "sidebar": "#13212d", "panel": "#14222e", "raised": "#1b2c3b",
        "border": "#263d4e", "text": "#eff4ff", "muted": "#abc3df", "blue": "#0095ff",
        "active": "#103456", "green": "#6cf3a3", "purple": "#bc65ed", "amber": "#ffbc59", "red": "#ff818b"}
LIGHT = {"background": "#eff4fa", "sidebar": "#e4edf6", "panel": "#ffffff", "raised": "#eaf1f8",
         "border": "#c8d7e6", "text": "#162b42", "muted": "#4e6680", "blue": "#0078df",
         "active": "#d1e7fd", "green": "#127a47", "purple": "#8d40ba", "amber": "#a26813", "red": "#bb3046"}


class UI:
    def __init__(self, root, theme="dark"):
        self.root = root
        self.colors = dict(DARK if theme == "dark" else LIGHT)
        self.font = "Segoe UI"
        self.icon_cache = {}
        style = ttk.Style(root)
        style.theme_use("clam")
        c = self.colors
        style.configure(".", background=c["panel"], foreground=c["text"], font=(self.font, 10), bordercolor=c["border"])
        style.configure("TFrame", background=c["panel"])
        style.configure("TLabel", background=c["panel"], foreground=c["text"])
        style.configure("TButton", padding=(13, 8), background=c["raised"], borderwidth=1, relief="flat", focuscolor=c["blue"])
        style.map("TButton", background=[("active", c["active"]), ("disabled", c["background"])], foreground=[("disabled", c["muted"])])
        style.configure("Primary.TButton", background=c["blue"], foreground="#ffffff", bordercolor=c["blue"])
        style.map("Primary.TButton", background=[("active", "#1489ed"), ("disabled", c["raised"])])
        style.configure("Danger.TButton", background=c["raised"], foreground=c["red"])
        style.configure("TEntry", fieldbackground=c["raised"], foreground=c["text"], insertcolor=c["text"], padding=8, borderwidth=1)
        style.configure("TCombobox", fieldbackground=c["raised"], background=c["raised"], foreground=c["text"], arrowcolor=c["muted"], padding=6)
        style.map("TCombobox", fieldbackground=[("readonly", c["raised"])], foreground=[("readonly", c["text"])])
        root.option_add("*TCombobox*Listbox.background", c["raised"])
        root.option_add("*TCombobox*Listbox.foreground", c["text"])
        root.option_add("*TCombobox*Listbox.selectBackground", c["active"])
        style.configure("Treeview", background=c["panel"], fieldbackground=c["panel"], foreground=c["text"],
                        rowheight=33, borderwidth=0, font=(self.font, 10))
        style.configure("Treeview.Heading", background=c["raised"], foreground=c["muted"], font=(self.font, 9), padding=7, relief="flat")
        style.map("Treeview", background=[("selected", c["active"])], foreground=[("selected", c["text"])])
        style.map("Treeview.Heading", background=[("active", c["active"])])
        style.configure("TScrollbar", background=c["raised"], troughcolor=c["panel"], arrowcolor=c["muted"], borderwidth=0)
        style.configure("TNotebook", background=c["background"], borderwidth=0)
        style.configure("TNotebook.Tab", padding=(17, 10), background=c["panel"], foreground=c["muted"])
        style.map("TNotebook.Tab", background=[("selected", c["active"])], foreground=[("selected", c["text"])])
        style.configure("TCheckbutton", background=c["panel"], foreground=c["text"], indicatorbackground=c["raised"], padding=4)
        style.map("TCheckbutton", background=[("active", c["panel"])])
        style.configure("TSpinbox", fieldbackground=c["raised"], foreground=c["text"], arrowcolor=c["muted"], padding=7)
        style.configure("Horizontal.TProgressbar", troughcolor=c["raised"], background=c["blue"], borderwidth=0)

    def frame(self, parent, *, color="panel", **kwargs):
        return tk.Frame(parent, bg=self.colors[color], **kwargs)

    def label(self, parent, text="", *, size=10, bold=False, color="text", background=None, **kwargs):
        kwargs.setdefault("anchor", "w")
        kwargs.setdefault("borderwidth", 0)
        kwargs.setdefault("padx", 0)
        kwargs.setdefault("pady", 0)
        return SmoothLabel(parent, text=text, bg=background or parent.cget("bg"), fg=self.colors.get(color, color),
                        font=(self.font, size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, command, *, primary=False, danger=False):
        pixels = 10 * float(self.root.tk.call("tk", "scaling"))
        color = "#ffffff" if primary else self.colors["red" if danger else "text"]
        normal = ImageTk.PhotoImage(text_bitmap(text, pixels, False, color, None), master=parent)
        disabled = ImageTk.PhotoImage(text_bitmap(text, pixels, False, self.colors["muted"], None), master=parent)
        button = ttk.Button(parent, text=text, image=(normal, "disabled", disabled), command=command,
                            style="Primary.TButton" if primary else "Danger.TButton" if danger else "TButton")
        button.images = (normal, disabled)
        return button

    def text(self, parent, **kwargs):
        return tk.Text(parent, bg=self.colors["panel"], fg=self.colors["text"], insertbackground=self.colors["text"],
                       selectbackground=self.colors["active"], font=("Cascadia Code", 10),
                       relief="flat", highlightthickness=0, padx=12, pady=12, wrap="word", **kwargs)


def draw_icon(canvas, name, x, y, size, color, width=1.8):
    scale = size / 24

    def line(*points, **options):
        coords = [x + value * scale if index % 2 == 0 else y + value * scale for index, value in enumerate(points)]
        canvas.create_line(*coords, fill=color, width=width, capstyle="round", joinstyle="round", **options)

    def rect(x1, y1, x2, y2):
        canvas.create_rectangle(x + x1 * scale, y + y1 * scale, x + x2 * scale, y + y2 * scale, outline=color, width=width)

    def oval(x1, y1, x2, y2):
        canvas.create_oval(x + x1 * scale, y + y1 * scale, x + x2 * scale, y + y2 * scale, outline=color, width=width)

    if name in {"shield", "safety"}:
        line(12, 2, 21, 6, 20, 15, 16, 20, 12, 23, 8, 20, 4, 15, 3, 6, 12, 2)
        line(7, 12, 11, 16, 17, 9)
    elif name == "home":
        line(2, 11, 12, 2, 22, 11)
        line(5, 10, 5, 22, 10, 22, 10, 15, 14, 15, 14, 22, 19, 22, 19, 10)
    elif name in {"cpu", "chip"}:
        rect(5, 5, 19, 19)
        rect(8, 8, 16, 16)
        for i in (7, 12, 17):
            line(i, 1, i, 5); line(i, 19, i, 23); line(1, i, 5, i); line(19, i, 23, i)
    elif name == "ram":
        rect(2, 6, 22, 18)
        for i in (6, 10, 14, 18):
            line(i, 9, i, 15)
        line(6, 18, 6, 21); line(18, 18, 18, 21)
    elif name in {"gpu", "monitor"}:
        rect(2, 3, 22, 17); line(12, 17, 12, 22); line(7, 22, 17, 22)
    elif name in {"disk", "storage"}:
        line(5, 3, 19, 3, 22, 14, 22, 22, 2, 22, 2, 14, 5, 3); line(2, 14, 22, 14); oval(16, 17, 18, 19)
    elif name == "folder":
        line(2, 6, 9, 6, 11, 9, 22, 9, 22, 21, 2, 21, 2, 6); line(2, 11, 22, 11)
    elif name in {"file", "reports"}:
        line(5, 2, 15, 2, 20, 7, 20, 22, 5, 22, 5, 2); line(15, 2, 15, 8, 20, 8)
        line(9, 12, 16, 12); line(9, 16, 16, 16)
    elif name in {"globe", "network"}:
        oval(2, 2, 22, 22); oval(7, 2, 17, 22); line(2, 12, 22, 12); line(5, 6, 19, 6); line(5, 18, 19, 18)
    elif name == "wifi":
        for i in range(3):
            canvas.create_arc(x + (1 + i * 4) * scale, y + (2 + i * 4) * scale,
                              x + (23 - i * 4) * scale, y + (24 - i * 1) * scale,
                              start=40, extent=100, style="arc", outline=color, width=width)
        oval(11, 20, 13, 22)
    elif name in {"history", "clock"}:
        oval(2, 2, 22, 22); line(12, 6, 12, 12, 17, 15)
    elif name == "process":
        rect(3, 3, 21, 22); line(3, 8, 21, 8); line(8, 8, 8, 22); line(12, 12, 18, 12); line(12, 16, 18, 16)
    elif name == "list":
        for i in (5, 12, 19):
            oval(2, i - 1, 4, i + 1); line(8, i, 22, i)
    elif name in {"chart", "activity"}:
        line(2, 3, 2, 22, 22, 22); line(4, 16, 8, 9, 13, 15, 19, 5, 23, 8)
    elif name == "check":
        oval(2, 2, 22, 22); line(6, 12, 10, 16, 18, 8)
    elif name == "search":
        oval(3, 2, 17, 16); line(15, 14, 22, 21)
    elif name == "diagnostics":
        line(5, 3, 5, 10, 8, 14, 12, 14, 15, 10, 15, 3); line(10, 14, 10, 18, 14, 22, 19, 22, 22, 18, 22, 12); oval(20, 8, 24, 12)
    elif name == "settings":
        points = []
        for i in range(32):
            angle = math.pi * 2 * i / 32
            radius = 10 if i % 4 in {0, 3} else 8
            points += [x + (12 + math.cos(angle) * radius) * scale, y + (12 + math.sin(angle) * radius) * scale]
        canvas.create_polygon(*points, outline=color, fill="", width=width); oval(8, 8, 16, 16)
    elif name == "play":
        canvas.create_polygon(x + 6 * scale, y + 3 * scale, x + 21 * scale, y + 12 * scale,
                              x + 6 * scale, y + 21 * scale, outline=color, fill=color)
    elif name == "arrow":
        line(2, 12, 21, 12); line(15, 6, 21, 12, 15, 18)
    else:
        rect(3, 3, 21, 21)


class Icon(tk.Label):
    def __init__(self, parent, ui, name, size=24, color="muted", background=None):
        key = (name, size, ui.colors.get(color, color))
        if key not in ui.icon_cache:
            painter = Painter(size + 4, size + 4)
            draw_icon(painter, name, 2, 2, size, key[2], width=1.8)
            ui.icon_cache[key] = ImageTk.PhotoImage(painter.finish(), master=parent)
        self.image = ui.icon_cache[key]
        super().__init__(parent, image=self.image, bg=background or parent.cget("bg"), borderwidth=0, highlightthickness=0)


class Card(tk.Frame):
    def __init__(self, parent, ui, title="", icon="", action=None, action_text="View All  →", padding=13):
        self.ui = ui
        super().__init__(parent, bg=ui.colors["panel"], highlightbackground=ui.colors["border"], highlightthickness=1)
        if title:
            head = ui.frame(self)
            head.pack(fill="x", padx=padding, pady=(11, 9))
            if icon:
                Icon(head, ui, icon, 21).pack(side="left", padx=(0, 9))
            ui.label(head, title, size=11, bold=True).pack(side="left")
            if action:
                link = ui.label(head, action_text, size=9, color="blue", cursor="hand2")
                link.pack(side="right")
                link.bind("<Button-1>", lambda _: action())
                link.bind("<Return>", lambda _: action())
                link.configure(takefocus=1)
            tk.Frame(self, bg=ui.colors["border"], height=1).pack(fill="x")
        self.content = ui.frame(self)
        self.content.pack(fill="both", expand=True, padx=padding, pady=padding if not title else (7, padding))
        # Small corner masks keep native child widgets while matching the
        # reference's softly rounded panel outline.
        self._corners = []
        radius = 7
        outer = parent.cget("bg")
        for flip_x, flip_y, relx, rely, anchor in ((False, False, 0, 0, "nw"), (True, False, 1, 0, "ne"),
                                                  (False, True, 0, 1, "sw"), (True, True, 1, 1, "se")):
            from PIL import Image, ImageDraw
            image = Image.new("RGB", (radius * SCALE, radius * SCALE), outer)
            draw = ImageDraw.Draw(image)
            draw.ellipse((0, 0, radius * SCALE * 2, radius * SCALE * 2), fill=ui.colors["border"])
            draw.ellipse((SCALE, SCALE, radius * SCALE * 2 - SCALE, radius * SCALE * 2 - SCALE), fill=ui.colors["panel"])
            image = image.resize((radius, radius), Image.Resampling.LANCZOS)
            if flip_x: image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if flip_y: image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            pixels = ImageTk.PhotoImage(image, master=self)
            corner = tk.Label(self, image=pixels, borderwidth=0, highlightthickness=0, bg=outer)
            corner.place(relx=relx, rely=rely, anchor=anchor)
            self._corners.append(pixels)


class Sparkline(tk.Canvas):
    def __init__(self, parent, ui, color="blue", height=52):
        self.ui, self.color = ui, color
        self.values = []
        self._pending = None
        self._signature = None
        self._photo = None
        super().__init__(parent, height=height, bg=parent.cget("bg"), highlightthickness=0)
        self.frame_item = self.create_image(0, 0, anchor="nw")
        self.bind("<Configure>", lambda _: self.request_draw())
        self.bind("<Destroy>", self._cleanup, add="+")

    def set(self, values):
        self.values = list(values)[-60:]
        self.request_draw()

    def request_draw(self):
        if self._pending is None:
            self._pending = self.after_idle(self.draw)

    def _cleanup(self, event):
        if event.widget is self and self._pending is not None:
            self.after_cancel(self._pending)

    def draw(self):
        self._pending = None
        width, height = max(1, self.winfo_width()), max(1, self.winfo_height())
        signature = (width, height, tuple(self.values), self.cget("bg"))
        if signature == self._signature: return
        self._signature = signature
        painter = Painter(width, height, self.cget("bg"))
        c = self.ui.colors
        for x in range(0, width, 16):
            painter.create_line(x, 2, x, height - 3, fill=c["raised"], width=0.5)
        painter.create_line(0, height - 3, width, height - 3, fill=c["border"], width=0.7)
        available = [float(value) for value in self.values if value is not None]
        if not available:
            text = text_bitmap("Unavailable", 11, False, c["muted"], self.cget("bg"))
            painter.image.paste(text.resize((text.width * SCALE, text.height * SCALE)), (8 * SCALE, max(0, (height - text.height) // 2) * SCALE))
        maximum = max(100.0, max(available, default=0) * 1.15) if self.color != "network" else max(1.0, max(available, default=0) * 1.15)
        color = c["blue" if self.color == "network" else self.color]
        segments, current = [], []
        for index, value in enumerate(self.values):
            x = index / max(1, len(self.values) - 1) * (width - 2)
            if value is None:
                if current: segments.append(current)
                current = []
            else:
                current.extend([x, height - 4 - max(0, min(maximum, value)) / maximum * (height - 8)])
        if current: segments.append(current)
        for points in segments:
            if len(points) >= 4:
                painter.create_polygon(points[0], height - 3, *points, points[-2], height - 3,
                                    fill=c["active"] if self.color in {"blue", "network"} else c["raised"], outline="")
                painter.create_line(*points, fill=color, width=1.6)
            else:
                painter.create_oval(points[0] - 2, points[1] - 2, points[0] + 2, points[1] + 2, fill=color, outline="")
        photo = ImageTk.PhotoImage(painter.finish(), master=self)
        self.itemconfigure(self.frame_item, image=photo)
        self._photo = photo


class MetricCard(Card):
    def __init__(self, parent, ui, title, icon, color):
        super().__init__(parent, ui, padding=10)
        head = ui.frame(self.content)
        head.pack(fill="x")
        Icon(head, ui, icon, 25, "blue").pack(side="left", padx=(0, 8))
        ui.label(head, title, size=11, bold=True).pack(side="left")
        self.value = ui.label(head, "Unavailable", size=10, bold=True)
        self.value.pack(side="right")
        self.secondary = ui.label(self.content, "Unavailable", size=9, color="muted", anchor="e")
        self.secondary.pack(fill="x", pady=(2, 2))
        self.chart = Sparkline(self.content, ui, color, 42)
        self.chart.pack(fill="x", pady=(2, 5))
        self.detail = ui.label(self.content, "Collecting read-only measurements", size=9, color="muted")
        self.detail.pack(fill="x")
        self.foot = ui.label(self.content, "", size=9, color="muted")
        self.foot.pack(fill="x", pady=(2, 0))

    def update_values(self, value, secondary, detail, foot, history):
        self.value.configure(text=value, font=(self.ui.font, 10 if value == "Unavailable" else 15, "bold"))
        self.secondary.configure(text=secondary)
        self.detail.configure(text=detail)
        self.foot.configure(text=foot)
        self.chart.set(history)


class Shield(tk.Label):
    def __init__(self, parent, ui, size=170):
        painter = Painter(size, size)
        ratio = size / 170
        for radius, color in ((76, "border"), (62, "blue"), (54, "border")):
            radius *= ratio
            painter.create_oval(size / 2 - radius, size / 2 - radius, size / 2 + radius, size / 2 + radius,
                             outline=ui.colors[color], width=1)
        for start, extent in ((35, 30), (135, 28), (210, 38), (275, 32)):
            painter.create_arc(13 * ratio, 13 * ratio, size - 13 * ratio, size - 13 * ratio, start=start, extent=extent, outline=ui.colors["blue"], width=3, style="arc")
        draw_icon(painter, "shield", size / 2 - 35 * ratio, size / 2 - 39 * ratio, 70 * ratio, ui.colors["blue"], width=4)
        self.image = ImageTk.PhotoImage(painter.finish(), master=parent)
        super().__init__(parent, bg=parent.cget("bg"), image=self.image, borderwidth=0, highlightthickness=0)


class Table(tk.Frame):
    def __init__(self, parent, ui, columns, *, height=12, selectmode="browse", scrollbars=True):
        super().__init__(parent, bg=ui.colors["panel"])
        self.columns = columns
        self.raw = {}
        self.sort_column, self.descending = None, False
        self.tree = SmoothTreeview(self, ui.colors, columns=[key for key, _, _ in columns], show="headings", height=height, selectmode=selectmode)
        for key, title, width in columns:
            self.tree.heading(key, text=title, anchor="w", command=lambda column=key: self.sort(column))
            self.tree.column(key, width=width, minwidth=65, anchor="w", stretch=True)
        ybar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xbar = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        if scrollbars:
            ybar.grid(row=0, column=1, sticky="ns")
            xbar.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1)
        self.tree.tag_configure("warning", foreground=ui.colors["amber"])
        self.tree.tag_configure("muted", foreground=ui.colors["muted"])

    def set_rows(self, rows):
        # rows: (stable ID, displayed values, sortable raw values, optional tags)
        selected = set(self.tree.selection())
        position = self.tree.yview()[0]
        current_order = self.tree.get_children()
        current = set(current_order)
        incoming = set()
        incoming_order = []
        self.raw = {}
        for row in rows:
            iid, values, raw = row[:3]
            tags = row[3] if len(row) > 3 else ()
            iid = str(iid)
            incoming.add(iid)
            incoming_order.append(iid)
            self.raw[iid] = raw
            if iid in current:
                if tuple(map(str, self.tree.item(iid, "values"))) != tuple(map(str, values)) or tuple(self.tree.item(iid, "tags")) != tuple(tags):
                    self.tree.item(iid, values=values, tags=tags)
            else:
                self.tree.insert("", "end", iid=iid, values=values, tags=tags)
        for iid in current - incoming:
            self.tree.delete(iid)
        if selected - incoming:
            self.tree.selection_set(list(selected & incoming))
        if self.sort_column:
            self.sort(self.sort_column, toggle=False)
        elif tuple(incoming_order) != current_order:
            self.tree.set_children('', *incoming_order)
        self.tree.yview_moveto(position)
        self.tree.request_paint()

    def sort(self, column, *, toggle=True):
        if toggle:
            self.descending = not self.descending if self.sort_column == column else False
        self.sort_column = column

        def key(iid):
            value = self.raw.get(iid, {}).get(column)
            return (value is None, value.casefold() if isinstance(value, str) else value if value is not None else 0)

        items = sorted(self.tree.get_children(), key=key, reverse=self.descending)
        items.sort(key=lambda iid: self.raw.get(iid, {}).get(column) is None)
        if list(self.tree.get_children()) != items:
            self.tree.set_children('', *items)
        for field, title, _ in self.columns:
            heading = title + ("  ↓" if self.descending else "  ↑") if field == column else title
            if self.tree.heading(field, 'text') != heading:
                self.tree.heading(field, text=heading)
        self.tree.request_paint()


class ScrollPage(tk.Frame):
    def __init__(self, parent, ui):
        super().__init__(parent, bg=ui.colors["background"])
        self.canvas = tk.Canvas(self, bg=ui.colors["background"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True)
        self.body = ui.frame(self.canvas, color="background")
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.window, width=event.width))
        self.canvas.bind("<Enter>", lambda _: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda _: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, event):
        if isinstance(event.widget, (ttk.Treeview, tk.Text, tk.Listbox)):
            return
        if self.winfo_exists() and self.winfo_height() < self.body.winfo_reqheight():
            self.canvas.yview_scroll(int(-event.delta / 120), "units")


def set_text(widget, text):
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", text)
    widget.configure(state="disabled")
