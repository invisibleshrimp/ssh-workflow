"""Small status icons at the right end of tree rows, e.g. a warning on a server whose last run deviated.

A ttk.Treeview can only show an image at the start of a row, so the marks are labels placed over
the tree and moved whenever the rows move (scrolling, opening folders, resizing, refreshing).
A mark on a server inside a closed folder is shown on the nearest visible folder instead.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from theme import SMALL_FONT, TEXT, px
from ui_actions import Tooltip


class TreeMarks:
    def __init__(self, tree, on_click=None, *, hover_tag="hover", on_badge_click=None):
        self.tree = tree
        self.on_click = on_click
        self.hover_tag = hover_tag
        self.marks = {}  # iid -> (image, tooltip text, severity)
        self.labels = {}
        self.badges = {}
        self.badge_labels = {}
        self.on_badge_click = on_badge_click
        self.reserved = {}
        # Called after the marks have moved, so row names can make room for them (TreeFit).
        self.after_layout = None
        self.pending = False
        scroll = tree.cget("yscrollcommand")

        def scrolled(first, last):
            if scroll:
                tree.tk.call(scroll, first, last)
            self.schedule()

        tree.configure(yscrollcommand=scrolled)
        for sequence in ("<Configure>", "<<TreeviewOpen>>", "<<TreeviewClose>>", "<<TreeviewSelect>>", "<Motion>",
                         "<Leave>"):
            tree.bind(sequence, lambda _event: self.schedule(), add="+")

    def set(self, iid, image, text, severity=0):
        self.marks[iid] = (image, text, severity)
        self.schedule()

    def clear(self):
        self.marks.clear()
        self.schedule()

    def set_badges(self, badges):
        if badges != self.badges:
            self.badges = badges
            self.schedule()

    def schedule(self):
        if not self.pending:
            self.pending = True
            self.tree.after_idle(self.layout)

    def visible_row(self, iid):
        """The row that shows ``iid``: itself, or its nearest ancestor when a folder above it is closed."""
        if not self.tree.exists(iid):
            return None
        shown = iid
        parent = self.tree.parent(iid)
        while parent:
            if not self.tree.item(parent, "open"):
                shown = parent
            parent = self.tree.parent(parent)
        return shown

    def background(self, row):
        style = ttk.Style(self.tree)
        name = self.tree.cget("style") or "Treeview"
        if row in self.tree.selection():
            states = ["selected", "focus"] if self.tree.focus_get() is self.tree else ["selected"]
            for state in (states, ["selected"]):
                color = style.lookup(name, "background", state) or style.lookup("Treeview", "background", state)
                if color:
                    return color
        if self.hover_tag and self.hover_tag in self.tree.item(row, "tags"):
            color = self.tree.tag_configure(self.hover_tag, "background")
            if color:
                return color
        return style.lookup(name, "fieldbackground") or style.lookup("Treeview", "fieldbackground") or "white"

    def layout(self):
        self.pending = False
        if not self.tree.winfo_exists():
            return
        marks = {iid: (*mark, "") for iid, mark in self.marks.items()}
        widths = self.place_marks(marks, self.labels, self.on_click, {})
        self.place_marks(self.badges, self.badge_labels, self.on_badge_click, widths)
        reserved = {row: width + px(9) for row, width in widths.items()}
        if reserved != self.reserved:
            self.reserved = reserved
            if self.after_layout is not None:
                self.after_layout()

    def place_marks(self, marks, labels, on_click, widths):
        # On a collapsed folder, show its highest-priority mark in each position.
        rows = {}
        for iid, (image, text, severity, caption) in marks.items():
            row = self.visible_row(iid)
            if row is None:
                continue
            if row != iid:
                text = f"{text} (i {self.tree.item(row, 'text')})"
            if row not in rows or severity > rows[row][2]:
                rows[row] = (image, text, severity, iid, caption)
        for row in list(labels):
            if row not in rows:
                labels.pop(row).destroy()
        width = self.tree.winfo_width()
        for row, (image, text, _severity, iid, caption) in rows.items():
            box = self.tree.bbox(row)
            label = labels.get(row)
            if not box:
                if label is not None:
                    label.place_forget()
                continue
            if label is None:
                label = labels[row] = tk.Label(
                    self.tree, borderwidth=0, highlightthickness=0, padx=0, pady=0,
                    cursor="hand2", font=SMALL_FONT, foreground=TEXT, compound="left",
                )
                label.tooltip = Tooltip(label, "")
                label.bind("<Button-1>", lambda _event, label=label: on_click and on_click(label.mark_iid))
            label.configure(image=image, text=f" {caption}" if caption else "", background=self.background(row))
            label.mark_iid = iid
            label.tooltip.text = text
            _x, y, _w, height = box
            label_width, label_height = label.winfo_reqwidth(), label.winfo_reqheight()
            inset = widths.get(row, 0)
            label.place(x=width - inset - label_width - px(8), y=y + (height - label_height) // 2,
                        width=label_width, height=label_height)
            widths[row] = inset + label_width + px(5)
        return widths

    def reserve(self, row):
        """Pixels a row needs free at its right end for its mark."""
        return self.reserved.get(row, 0)
