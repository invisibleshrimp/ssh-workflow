from __future__ import annotations

import math
import sys
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import font

from icons import SHAPES, icon_set

# Menu icon names that differ from the icon set's names.
MENU_ICONS = {
    "run": "play_outline", "stop": "stop_outline", "remove": "trash", "paste": "clipboard",
    "up": "arrow_up", "down": "arrow_down", "icon": "star", "category": "layers",
}

from theme import (
    ACCENT_TEXT, DIM as THEME_DIM, EDGE, ELEVATED, ERROR_TEXT, FAINT, FONT, HOVER, MUTED as THEME_MUTED, SMALL_FONT,
    TEXT as THEME_TEXT,
)


PANEL = ELEVATED
TRANSPARENT = "#010203"
BORDER = EDGE
HIGHLIGHT = HOVER
TEXT = THEME_TEXT
MUTED = THEME_MUTED
DIM = FAINT
SHORTCUT = THEME_DIM
GREEN = ACCENT_TEXT
RED = ERROR_TEXT


@dataclass
class Entry:
    label: str
    command: Callable[[], object] | None
    icon: str
    state: str
    shortcut: str


def rounded(canvas, left, top, right, bottom, radius, **options):
    r = min(radius, (right - left) / 2, (bottom - top) / 2)
    points = []
    for x, y, start in (
        (right - r, top + r, -90), (right - r, bottom - r, 0),
        (left + r, bottom - r, 90), (left + r, top + r, 180),
    ):
        for degrees in range(start, start + 91, 15):
            angle = math.radians(degrees)
            points.extend((x + r * math.cos(angle), y + r * math.sin(angle)))
    return canvas.create_polygon(points, **options)


def draw_icon(canvas, name, x, y, scale, color):
    def points(values):
        return [origin + value * scale for origin, value in zip((x, y) * (len(values) // 2), values)]

    def line(*values):
        canvas.create_line(*points(values), fill=color, width=max(1, scale * 1.4), capstyle="round", joinstyle="round")

    def box(*values):
        canvas.create_rectangle(*points(values), outline=color, width=max(1, scale * 1.3))

    def circle(*values):
        canvas.create_oval(*points(values), outline=color, width=max(1, scale * 1.3))

    if name == "terminal":
        box(1, 3, 15, 13)
        line(4, 6, 6, 8, 4, 10)
        line(8, 10, 12, 10)
    elif name == "run":
        line(5, 3, 12, 8, 5, 13, 5, 3)
    elif name == "stop":
        circle(2, 2, 14, 14)
        box(6, 6, 10, 10)
    elif name == "edit":
        line(2, 14, 3, 10, 12, 1, 15, 4, 6, 13, 2, 14)
        line(10, 3, 13, 6)
    elif name == "key":
        circle(1, 4, 9, 12)
        circle(4, 7, 6, 9)
        line(9, 8, 15, 8, 15, 10, 13, 10, 13, 8)
    elif name == "copy":
        box(5, 2, 14, 12)
        line(2, 5, 2, 15, 11, 15)
    elif name == "remove":
        line(2, 4, 14, 4)
        line(6, 2, 10, 2)
        line(4, 4, 4, 14, 12, 14, 12, 4)
        line(7, 6, 7, 12)
        line(9, 6, 9, 12)
    elif name == "folder":
        line(1, 13, 1, 4, 6, 4, 8, 6, 15, 6, 15, 13, 1, 13)
    elif name == "add":
        line(3, 8, 13, 8)
        line(8, 3, 8, 13)
    elif name == "paste":
        box(3, 4, 13, 14)
        line(5, 4, 5, 2, 11, 2, 11, 4)
        line(6, 7, 10, 7)
        line(6, 10, 10, 10)
    elif name == "up":
        line(8, 13, 8, 3, 4, 7)
        line(8, 3, 12, 7)
    elif name == "down":
        line(8, 3, 8, 13, 4, 9)
        line(8, 13, 12, 9)
    elif name == "server":
        box(2, 2, 14, 7)
        box(2, 9, 14, 14)
        line(4.5, 4.5, 5, 4.5)
        line(4.5, 11.5, 5, 11.5)
    elif name == "check":
        line(3, 8, 6, 11, 13, 4)


class ContextMenu:
    """Borderless application popup that works from modal and detached windows."""

    def __init__(self, parent):
        self.parent = parent
        self.entries = []
        self.window = None
        self.active = None

    def add_command(self, *, label, command, icon="check", state="normal", shortcut=""):
        self.entries.append(Entry(label, command, icon, state, shortcut))

    def add_separator(self):
        self.entries.append(None)

    def clear(self):
        self.entries.clear()

    def entryconfigure(self, index, *, state):
        self.entries[index].state = state

    def invoke(self, index):
        entry = self.entries[index]
        if entry is not None and entry.state != "disabled":
            self.dismiss()
            if entry.command is not None:
                entry.command()
        return "break"

    def show(self, x, y):
        self.dismiss()
        if not self.entries:
            return
        owner = self.parent.winfo_toplevel()
        other = getattr(owner, "_application_menu", None)
        if other is not None:
            other.dismiss()
        owner._application_menu = self
        self.focus_before = owner.focus_get()
        self.previous_grab = owner.grab_current()
        self.grab_mode = self.previous_grab.grab_status() if self.previous_grab else None
        self.owner = owner
        self.window = tk.Toplevel(owner, background=PANEL, takefocus=True)
        self.window.withdraw()
        self.window.transient(owner)
        self.window.overrideredirect(True)
        outside = TRANSPARENT if sys.platform == "win32" else PANEL
        if sys.platform == "win32":
            self.window.attributes("-transparentcolor", outside)
        chrome = tk.Canvas(self.window, background=outside, highlightthickness=0, borderwidth=0)
        chrome.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(chrome, background=PANEL, highlightthickness=0, borderwidth=0, cursor="arrow")
        text_font = self.text_font = font.Font(self.window, font=FONT)
        key_font = self.key_font = font.Font(self.window, font=SMALL_FONT)
        scale = max(1, self.window.winfo_fpixels("1i") / 96)
        inset = round(5 * scale)
        row_height = round(32 * scale)
        separator_height = round(9 * scale)
        label_x = round(38 * scale) - inset
        entries = [entry for entry in self.entries if entry is not None]
        width = max(
            round(232 * scale),
            label_x + round(44 * scale) + max(
                (text_font.measure(entry.label) + key_font.measure(entry.shortcut) for entry in entries), default=0,
            ),
        )
        self.rows = []
        top = 0
        for index, entry in enumerate(self.entries):
            height = row_height if entry is not None else separator_height
            self.rows.append((index, top, top + height))
            top += height
        total = top + 2 * inset
        left, upper, right, lower = self.work_area(x, y)
        width = min(width, right - left)
        height = min(total, lower - upper)
        inner_width, inner_height = width - 2 * inset, height - 2 * inset
        self.canvas.configure(
            width=inner_width, height=inner_height, scrollregion=(0, 0, inner_width, top), yscrollincrement=1,
        )
        rounded(chrome, 1, 1, width - 2, height - 2, 8 * scale, fill=PANEL, outline=BORDER, width=1)
        chrome.create_window(inset, inset, anchor="nw", window=self.canvas)
        self.highlights = {}
        for index, start, end in self.rows:
            entry = self.entries[index]
            middle = (start + end) / 2
            if entry is None:
                self.canvas.create_line(round(6 * scale), middle, inner_width - round(6 * scale), middle, fill=BORDER, width=1)
                continue
            self.highlights[index] = rounded(
                self.canvas, 1, start + 1, inner_width - 1, end - 1, 5 * scale, fill=HIGHLIGHT, state="hidden",
            )
            enabled = entry.state != "disabled"
            name_color = RED if entry.icon == "remove" else TEXT
            icon_color = GREEN if entry.icon == "terminal" else RED if entry.icon == "remove" else MUTED
            # The same anti-aliased icons as the rest of the app; the old line drawings are a fallback.
            name = MENU_ICONS.get(entry.icon, entry.icon)
            if name in SHAPES:
                image = icon_set(self.parent._root()).get(name, icon_color if enabled else DIM, size=round(15 * scale))
                self.canvas.create_image(13 * scale - inset + 1 + 7 * scale, middle, image=image)
            elif entry.icon:
                draw_icon(
                    self.canvas, entry.icon, 13 * scale - inset + 1, middle - 8 * scale, scale * 0.9,
                    icon_color if enabled else DIM,
                )
            self.canvas.create_text(
                label_x, middle, text=entry.label, anchor="w", fill=name_color if enabled else DIM, font=text_font,
            )
            if entry.shortcut:
                self.canvas.create_text(
                    inner_width - 10 * scale, middle, text=entry.shortcut, anchor="e",
                    fill=SHORTCUT if enabled else DIM, font=key_font,
                )

        x = max(left, min(x, right - width))
        y = max(upper, min(y, lower - height))
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.bind("<Motion>", self.hover)
        self.window.bind("<ButtonPress-1>", self.press)
        self.window.bind("<ButtonPress-3>", self.press)
        self.window.bind("<ButtonRelease-1>", self.release)
        self.window.bind("<MouseWheel>", self.wheel)
        self.window.bind("<KeyPress>", self.key)
        self.window.bind("<FocusOut>", self.focus_out)
        self.window.bind("<Destroy>", self.destroyed)
        self.window.deiconify()
        self.window.update_idletasks()
        self.window.lift()
        self.window.grab_set()
        self.window.focus_set()
        self.move(1)

    def dismiss(self, *, restore_focus=True):
        if self.window is None:
            return
        window, self.window = self.window, None
        if window.grab_current() is window:
            window.grab_release()
        window.destroy()
        self.active = None
        self.owner._application_menu = None
        if self.previous_grab is not None and self.previous_grab.winfo_viewable():
            if self.grab_mode == "global":
                self.previous_grab.grab_set_global()
            else:
                self.previous_grab.grab_set()
        if restore_focus and self.focus_before is not None and self.focus_before.winfo_viewable():
            self.focus_before.focus_force()

    def destroyed(self, event):
        if event.widget is self.window:
            self.window = None
            self.active = None

    def focus_out(self, _event):
        if self.window:
            self.window.after_idle(self.check_focus)

    def check_focus(self):
        if self.window and self.window.focus_get() is not self.window:
            self.dismiss(restore_focus=False)

    def highlight(self, index):
        if self.active is not None:
            self.canvas.itemconfigure(self.highlights[self.active], state="hidden")
        self.active = index
        if index is not None:
            self.canvas.itemconfigure(self.highlights[index], state="normal")

    def row_at(self, event):
        x = event.x_root - self.canvas.winfo_rootx()
        y = event.y_root - self.canvas.winfo_rooty()
        if 0 <= x < self.canvas.winfo_width() and 0 <= y < self.canvas.winfo_height():
            point = self.canvas.canvasy(y)
            for index, start, end in self.rows:
                entry = self.entries[index]
                if start <= point < end and entry is not None and entry.state != "disabled":
                    return index
        return None

    def hover(self, event):
        index = self.row_at(event)
        if index != self.active:
            self.highlight(index)

    def press(self, event):
        if not (
            self.window.winfo_rootx() <= event.x_root < self.window.winfo_rootx() + self.window.winfo_width()
            and self.window.winfo_rooty() <= event.y_root < self.window.winfo_rooty() + self.window.winfo_height()
        ):
            self.dismiss()
        return "break"

    def release(self, event):
        index = self.row_at(event)
        return self.invoke(index) if index is not None else "break"

    def wheel(self, event):
        self.canvas.yview_scroll(-int(event.delta / 120) * 40, "units")
        return "break"

    def move(self, step):
        enabled = [index for index, entry in enumerate(self.entries) if entry is not None and entry.state != "disabled"]
        if not enabled:
            return
        position = enabled.index(self.active) if self.active in enabled else (-1 if step > 0 else 0)
        index = enabled[(position + step) % len(enabled)]
        self.highlight(index)
        _, start, end = self.rows[index]
        offset = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        if start < offset or end > offset + height:
            destination = start if start < offset else end - height
            self.canvas.yview_moveto(destination / self.rows[-1][-1])

    def key(self, event):
        if event.keysym == "Escape":
            self.dismiss()
        elif event.keysym in ("Down", "Tab"):
            self.move(-1 if event.state & 1 else 1)
        elif event.keysym == "Up":
            self.move(-1)
        elif event.keysym in ("Return", "KP_Enter", "space") and self.active is not None:
            return self.invoke(self.active)
        else:
            shortcut = event.keysym
            if event.state & 4:
                shortcut = ("Ctrl+Shift+" if event.state & 1 else "Ctrl+") + shortcut.upper()
            for index, entry in enumerate(self.entries):
                if entry is not None and entry.shortcut == shortcut and entry.state != "disabled":
                    return self.invoke(index)
        return "break"

    def work_area(self, x, y):
        if sys.platform == "win32":
            import ctypes as ct
            from ctypes import wintypes as wt

            class MonitorInfo(ct.Structure):
                _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]

            user = ct.WinDLL("user32")
            user.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
            user.MonitorFromPoint.restype = wt.HMONITOR
            user.GetMonitorInfoW.argtypes = [wt.HMONITOR, ct.POINTER(MonitorInfo)]
            info = MonitorInfo(ct.sizeof(MonitorInfo))
            if user.GetMonitorInfoW(user.MonitorFromPoint(wt.POINT(x, y), 2), ct.byref(info)):
                return info.work.left, info.work.top, info.work.right, info.work.bottom
        return 0, 0, self.parent.winfo_screenwidth(), self.parent.winfo_screenheight()
