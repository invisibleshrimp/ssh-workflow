"""Drag rows of a ttk.Treeview to move them: between rows, or into a row that accepts items."""
from __future__ import annotations

import time
import tkinter as tk

from theme import ACCENT, EDGE, ELEVATED, ERROR, ERROR_TEXT, SECONDARY, SMALL_FONT, px

DROP_OK = "#163a30"
DROP_BAD = "#2c1b1e"


class TreeDrag:
    """Callbacks:

    ``items_for(row)`` lists what a drag from ``row`` carries.
    ``zone_for(items, target, fraction)`` returns "before", "after" or "into" for a pointer at
    ``fraction`` (0 top - 1 bottom) of the target row.
    ``check(items, target, zone)`` returns (allowed, label) and ``drop(items, target, zone)`` moves.
    ``target`` is "" for the empty space below the rows.
    """

    def __init__(self, tree, items_for, zone_for, check, drop, *, threshold=6):
        self.tree = tree
        self.items_for = items_for
        self.zone_for = zone_for
        self.check = check
        self.drop = drop
        self.threshold = threshold
        self.start = None
        self.row = None
        self.items = None
        self.target = None
        self.tip = None
        self.scrolled = 0.0
        # A thin line shows where the item lands when dropped between rows.
        self.line = tk.Frame(tree, height=max(2, px(2)), background=ACCENT)
        tree.tag_configure("drop", background=DROP_OK)
        tree.tag_configure("dropbad", background=DROP_BAD)
        tree.bind("<ButtonPress-1>", self.press, add="+")
        tree.bind("<B1-Motion>", self.motion, add="+")
        tree.bind("<ButtonRelease-1>", self.release, add="+")
        tree.bind("<Escape>", lambda _event: self.cancel(), add="+")

    @property
    def active(self):
        return self.items is not None

    def press(self, event):
        self.cancel()
        row = self.tree.identify_row(event.y)
        element = self.tree.identify_element(event.x, event.y)
        # The expand arrow toggles folders; on rows without children that area is blank and can start a drag.
        on_arrow = element.endswith("indicator") and bool(row and self.tree.get_children(row))
        self.row = row if row and not on_arrow else None
        self.start = (event.x, event.y)

    def locate(self, y):
        target = self.tree.identify_row(y)
        if not target:
            return "", "into"
        _x, top, _width, height = self.tree.bbox(target)
        fraction = (y - top) / max(1, height)
        return target, self.zone_for(self.items, target, fraction)

    def motion(self, event):
        if self.row is None:
            return None
        if not self.active:
            if abs(event.x - self.start[0]) + abs(event.y - self.start[1]) < self.threshold:
                return None
            self.items = self.items_for(self.row)
            if not self.items:
                self.row = None
                self.items = None
                return None
            self.tree.configure(cursor="fleur")
        # Scroll when the pointer is at the very edge, at most a few rows a second, so a
        # row near the edge can still be targeted.
        height = self.tree.winfo_height()
        edge = -1 if event.y < px(5) else 1 if event.y > height - px(5) else 0
        now = time.monotonic()
        if edge and now - self.scrolled > 0.12:
            self.scrolled = now
            self.tree.yview_scroll(edge, "units")
        target, zone = self.locate(event.y)
        allowed, label = self.check(self.items, target, zone)
        self.mark(target, zone, allowed)
        self.show_tip(event, label, allowed)
        return "break"

    def release(self, event):
        if not self.active:
            self.row = None
            return None
        items = self.items
        target, zone = self.locate(event.y)
        allowed, _label = self.check(items, target, zone)
        self.cancel()
        if allowed:
            self.tree.after_idle(lambda: self.drop(items, target, zone))
        return "break"

    def mark(self, target, zone, allowed):
        if self.target and self.tree.exists(self.target):
            self.tree.tk.call(self.tree, "tag", "remove", "drop", (self.target,))
            self.tree.tk.call(self.tree, "tag", "remove", "dropbad", (self.target,))
        self.target = target
        self.line.place_forget()
        if target and zone == "into":
            self.tree.tk.call(self.tree, "tag", "add", "drop" if allowed else "dropbad", (target,))
        elif target:
            x, top, _width, height = self.tree.bbox(target)
            y = top if zone == "before" else top + height
            self.line.configure(background=ACCENT if allowed else ERROR)
            self.line.place(x=max(0, x - px(4)), y=max(0, y - 1), relwidth=1, width=-max(0, x - px(4)))
            self.line.lift()
        self.tree.configure(cursor="fleur" if allowed else "no")

    def show_tip(self, event, text, allowed):
        if not text:
            if self.tip is not None:
                self.tip.withdraw()
            return
        if self.tip is None:
            self.tip = tk.Toplevel(self.tree, background=EDGE)
            self.tip.overrideredirect(True)
            self.tip.attributes("-topmost", True)
            self.tip_label = tk.Label(
                self.tip, background=ELEVATED, font=SMALL_FONT, padx=px(8), pady=px(4), justify="left",
                wraplength=px(360),
            )
            self.tip_label.pack(padx=1, pady=1)
        self.tip_label.configure(text=text, foreground=SECONDARY if allowed else ERROR_TEXT)
        self.tip.deiconify()
        self.tip.geometry(f"+{event.x_root + px(16)}+{event.y_root + px(14)}")

    def cancel(self):
        self.mark(None, "into", True)
        self.tree.configure(cursor="")
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None
        self.items = None
        self.row = None
