"""Antialiased, bounded bitmap rendering without changing Windows font settings."""
from functools import lru_cache
import math
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk

SCALE = 3


@lru_cache(maxsize=48)
def font_at(pixels, bold=False):
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for path in (fonts / ("segoeuib.ttf" if bold else "segoeui.ttf"),
                 "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(str(path), max(1, pixels))
        except OSError:
            continue
    return ImageFont.load_default(size=max(1, pixels))


def text_bitmap(text, pixels, bold, foreground, background, wrap=0, justify="left"):
    """Keep a full line box so changing numbers never changes card height."""
    font = font_at(max(1, round(pixels * SCALE)), bold)
    lines = []
    for paragraph in str(text).split("\n"):
        if not wrap:
            lines.append(paragraph)
            continue
        line = ""
        for word in paragraph.split(" "):
            proposed = line + (" " if line else "") + word
            if line and font.getlength(proposed) > wrap * SCALE:
                lines.append(line)
                line = word
            else:
                line = proposed
        lines.append(line)
    ascent, descent = font.getmetrics()
    line_height = ascent + descent + SCALE
    width = max(SCALE, math.ceil(max((font.getlength(line) for line in lines), default=0)) + 2 * SCALE)
    height = max(SCALE, len(lines) * line_height)
    image = Image.new("RGBA" if background is None else "RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        length = font.getlength(line)
        x = SCALE if justify == "left" else (width - length) / 2 if justify == "center" else width - length - SCALE
        draw.text((x, index * line_height), line, font=font, fill=foreground, anchor="lt")
    return image.resize((math.ceil(width / SCALE), math.ceil(height / SCALE)), Image.Resampling.LANCZOS)


class SmoothLabel(tk.Label):
    """A native label retaining its text, focus and variable behavior."""
    def __init__(self, parent, **kwargs):
        self._pending = None
        self._signature = None
        self._photo = None
        self._variable = kwargs.get("textvariable")
        self._trace = None
        super().__init__(parent, **kwargs)
        if self._variable is not None:
            self._trace = self._variable.trace_add("write", lambda *_: self.request_render())
        self.bind("<Destroy>", self._cleanup, add="+")
        self.render()

    def configure(self, cnf=None, **kwargs):
        if not isinstance(cnf, dict) and not kwargs:
            return super().configure(cnf)
        options = dict(cnf or {})
        options.update(kwargs)
        # Even an unchanged native configure invalidates the label and its layout.
        options = {key: value for key, value in options.items() if value is not None and
                   not self.tk.getboolean(self.tk.call('string', 'equal', self.cget(key), value))}
        if options:
            result = super().configure(options)
            self.request_render()
            return result

    config = configure

    def request_render(self):
        if self._pending is None and self.winfo_exists():
            self._pending = self.after_idle(self.render)

    def render(self):
        self._pending = None
        if not self.winfo_exists():
            return
        values = self.tk.splitlist(self.cget("font"))
        size = int(values[1]) if len(values) > 1 else 10
        pixels = abs(size) if size < 0 else size * float(self.tk.call("tk", "scaling"))
        text = self._variable.get() if self._variable is not None else self.cget("text")
        signature = (text, round(pixels, 2), "bold" in values, self.cget("fg"), self.cget("bg"),
                     self.winfo_pixels(self.cget("wraplength")), self.cget("justify"))
        if signature == self._signature:
            return
        self._signature = signature
        image = text_bitmap(*signature)
        photo = ImageTk.PhotoImage(image, master=self)
        super().configure(image=photo)
        self._photo = photo

    def _cleanup(self, event):
        if event.widget is not self:
            return
        if self._pending is not None:
            self.after_cancel(self._pending)
        if self._trace is not None:
            self._variable.trace_remove("write", self._trace)


class Painter:
    """Small adapter sharing the app's icon geometry at three times resolution."""
    def __init__(self, width, height, background=None):
        self.size = (max(1, width), max(1, height))
        self.image = Image.new("RGBA", (self.size[0] * SCALE, self.size[1] * SCALE), background)
        self.draw = ImageDraw.Draw(self.image)

    @staticmethod
    def coordinates(coords):
        return [value * SCALE for value in coords]

    def create_line(self, *coords, fill, width=1, **_):
        points = list(zip(coords[::2], coords[1::2]))
        self.draw.line([(x * SCALE, y * SCALE) for x, y in points], fill=fill, width=max(1, round(width * SCALE)), joint="curve")
        radius = width * SCALE / 2
        for x, y in points:
            self.draw.ellipse((x * SCALE - radius, y * SCALE - radius, x * SCALE + radius, y * SCALE + radius), fill=fill)

    def create_rectangle(self, *coords, outline, width=1):
        self.draw.rectangle(self.coordinates(coords), outline=outline, width=max(1, round(width * SCALE)))

    def create_oval(self, *coords, outline=None, width=1, fill=None):
        self.draw.ellipse(self.coordinates(coords), outline=outline or None, fill=fill or None, width=max(1, round(width * SCALE)))

    def create_polygon(self, *coords, outline=None, fill=None, width=1):
        points = list(zip(coords[::2], coords[1::2]))
        scaled = [(x * SCALE, y * SCALE) for x, y in points]
        self.draw.polygon(scaled, fill=fill or None)
        if outline:
            self.create_line(*(coords + coords[:2]), fill=outline, width=width)

    def create_arc(self, *coords, start, extent, outline, width=1, **_):
        self.draw.arc(self.coordinates(coords), -start - extent, -start, fill=outline, width=max(1, round(width * SCALE)))

    def finish(self):
        return self.image.resize(self.size, Image.Resampling.LANCZOS)


def apply_window_style(root, ui):
    asset = Path(__file__).resolve().parents[2] / "assets" / "safeops.png"
    if asset.is_file():
        with Image.open(asset) as source:
            image = source.convert("RGBA").resize((32, 32), Image.Resampling.LANCZOS)
    else:
        # The installed Python package can render its icon without repository assets.
        from safeops.gui.widgets import draw_icon
        painter = Painter(32, 32)
        draw_icon(painter, "shield", 2, 2, 28, ui.colors["blue"], width=2.4)
        image = painter.finish()
    root.safeops_icon = ImageTk.PhotoImage(image, master=root)
    root.iconphoto(True, root.safeops_icon)
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        try:
            root.update_idletasks()
            user = ctypes.WinDLL("user32", use_last_error=True)
            user.GetParent.argtypes = [wintypes.HWND]
            user.GetParent.restype = wintypes.HWND
            hwnd = user.GetParent(root.winfo_id())
            user.GetClassLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user.GetClassLongW.restype = wintypes.DWORD
            user.SetClassLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
            user.SetClassLongW.restype = wintypes.DWORD
            # Tk already redraws changed geometry; Windows' full-class redraw doubles that work.
            for handle in (root.winfo_id(), hwnd):
                if not handle: continue
                style = user.GetClassLongW(handle, -26)  # GCL_STYLE
                if style & 0x4000: continue  # Never alter a shared Windows class.
                ctypes.set_last_error(0)
                previous = user.SetClassLongW(handle, -26, style & ~0x0003)  # CS_HREDRAW | CS_VREDRAW
                if not previous and ctypes.get_last_error():
                    raise ctypes.WinError(ctypes.get_last_error())
            dwm = ctypes.WinDLL("dwmapi")
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            dark = ctypes.c_int(ui.colors["background"] == "#050505")
            dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        except (OSError, AttributeError):
            pass


class SmoothTreeview(ttk.Treeview):
    """Native selection, scrolling and keyboard behavior with smooth cell text.

    A single complete bitmap covers the visible cells. Pointer events are
    forwarded to the real native table, including timestamps and modifiers.
    Only visible rows are painted; scans with thousands of files stay bounded.
    """
    def __init__(self, parent, colors, **kwargs):
        self.colors = colors
        self._pending = None
        self._photo = None
        self._signature = None
        super().__init__(parent, **kwargs)
        self.overlay = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg=colors["panel"], takefocus=0)
        self.overlay.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame_item = self.overlay.create_image(0, 0, anchor="nw")
        for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>", "<B1-Motion>"):
            self.overlay.bind(sequence, lambda event, seq=sequence: self.forward_pointer(event, seq))
        self.overlay.bind("<MouseWheel>", self.forward_wheel)
        self.bind("<Configure>", lambda _: self.request_paint(), add="+")
        self.bind("<Map>", lambda _: self.request_paint(), add="+")
        self.bind("<<TreeviewSelect>>", lambda _: self.request_paint(), add="+")
        self.bind("<KeyRelease>", lambda _: self.request_paint(), add="+")
        self.bind("<Destroy>", self.cleanup, add="+")

    def forward_pointer(self, event, sequence):
        self.focus_set()
        self.event_generate(sequence, x=event.x, y=event.y, state=event.state, time=event.time)
        self.request_paint()
        return "break"

    def forward_wheel(self, event):
        self.event_generate("<MouseWheel>", delta=event.delta, state=event.state)
        self.request_paint()
        return "break"

    def configure(self, cnf=None, **kwargs):
        for field in ("yscrollcommand", "xscrollcommand"):
            if field in kwargs and callable(kwargs[field]):
                callback = kwargs[field]
                def scrolled(*args, original=callback):
                    original(*args)
                    self.request_paint()
                kwargs[field] = scrolled
        result = super().configure(cnf, **kwargs)
        if kwargs: self.request_paint()
        return result

    config = configure

    def request_paint(self):
        if self._pending is None and self.winfo_exists():
            self._pending = self.after_idle(self.paint)

    def cleanup(self, event):
        if event.widget is self and self._pending is not None:
            self.after_cancel(self._pending)

    def paint(self):
        self._pending = None
        if not self.winfo_exists(): return
        width, height = self.winfo_width(), self.winfo_height()
        if width < 2 or height < 2: return
        if self._photo is not None and not self.winfo_ismapped(): return
        scaling = float(self.tk.call("tk", "scaling"))
        columns = tuple((column, self.column(column, 'width'), self.heading(column, 'text')) for column in self['columns'])
        head_height = max((y + 1 for y in range(min(60, height)) if self.identify_region(8, y) == "heading"), default=32)
        selected = set(self.selection())
        rows = []
        y = head_height + 1
        seen = set()
        while y < height:
            iid = self.identify_row(y)
            if not iid: break  # Empty space below the last row needs no per-pixel Tk queries.
            if iid in seen:
                y += 1
                continue
            seen.add(iid)
            row = self.item(iid)
            boxes = tuple(self.bbox(iid, column) for column, _, _ in columns)
            if not any(boxes):
                y += 1
                continue
            _, row_y, _, row_height = next(box for box in boxes if box)
            rows.append((iid, tuple(row['values']), tuple(row['tags']), boxes, iid in selected))
            y = max(y + 1, row_y + row_height)
        signature = (width, height, scaling, head_height, columns, self.xview()[0], tuple(rows))
        if signature == self._signature: return
        painter = Painter(width, height, self.colors['panel'])
        font = font_at(round(10 * scaling * SCALE))
        header_font = font_at(round(9 * scaling * SCALE))
        painter.draw.rectangle((0, 0, width * SCALE, head_height * SCALE), fill=self.colors["raised"])

        def cell(text, x, y, cell_width, row_height, color, chosen_font):
            text = str(text).replace("\n", " ")
            available = max(0, cell_width - 15) * SCALE
            if chosen_font.getlength(text) > available:
                low, high = 0, len(text)
                while low < high:
                    middle = (low + high + 1) // 2
                    if chosen_font.getlength(text[:middle] + "…") <= available: low = middle
                    else: high = middle - 1
                text = text[:low] + "…" if available >= chosen_font.getlength("…") else ""
            painter.draw.text(((x + 7) * SCALE, (y + row_height / 2) * SCALE), text, fill=color, font=chosen_font, anchor="lm")

        x = -round(self.xview()[0] * sum(width for _, width, _ in columns))
        for column, cell_width, heading in columns:
            if x < width and x + cell_width > 0:
                cell(heading, x, 0, cell_width, head_height, self.colors["muted"], header_font)
            x += cell_width
        for iid, values, tags, boxes, chosen in rows:
            _, row_y, _, row_height = next(box for box in boxes if box)
            if chosen:
                painter.draw.rectangle((0, row_y * SCALE, width * SCALE, (row_y + row_height) * SCALE), fill=self.colors["active"])
            color = self.colors["amber"] if "warning" in tags else self.colors["muted"] if "muted" in tags else self.colors["text"]
            for value, box in zip(values, boxes):
                if box and box[0] < width and box[0] + box[2] > 0:
                    cell(value, *box, color, font)
        photo = ImageTk.PhotoImage(painter.finish(), master=self)
        self.overlay.itemconfigure(self.frame_item, image=photo)
        self._photo = photo
        self._signature = signature
