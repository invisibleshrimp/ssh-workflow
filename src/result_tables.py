from __future__ import annotations

import re
from dataclasses import dataclass
from tkinter import ttk

from i18n import tr
from theme import ALTERNATE, px
from ui_actions import MenuCombobox


BORDER = re.compile(r"\+(?:-+\+)+")


@dataclass(frozen=True)
class OutputTable:
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def parse_mysql_tables(text):
    """Read complete MySQL-style tables while leaving other output in the raw view."""
    lines = text.splitlines()
    tables = []
    start = 0
    while start + 3 < len(lines):
        border = lines[start].rstrip()
        if not BORDER.fullmatch(border) or lines[start + 2].rstrip() != border:
            start += 1
            continue
        positions = [index for index, char in enumerate(border) if char == "+"]
        columns = _parse_row(lines[start + 1], positions)
        if columns is None:
            start += 1
            continue
        end = start + 3
        rows = []
        while end < len(lines) and lines[end].rstrip() != border:
            row = _parse_row(lines[end], positions)
            if row is None:
                break
            rows.append(row)
            end += 1
        if end < len(lines) and lines[end].rstrip() == border:
            tables.append(OutputTable(columns, tuple(rows)))
            start = end + 1
        else:
            start = end
    return tuple(tables)


def _parse_row(line, positions):
    line = line.rstrip()
    if not line.startswith("|") or not line.endswith("|"):
        return None
    values = line[1:-1].split("|")
    if len(values) == len(positions) - 1:
        return tuple(value.strip() for value in values)
    if len(line) == positions[-1] + 1 and all(line[index] == "|" for index in positions):
        return tuple(line[left + 1:right].strip() for left, right in zip(positions, positions[1:]))
    return None


class ResultTables(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, style="Well.TFrame", padding=px(2))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.groups = {}
        self.current = None
        self.column_widths = []
        self.choice = MenuCombobox(self, state="readonly", width=28)
        self.choice.bind("<<ComboboxSelected>>", self.show_selected)
        self.tree = ttk.Treeview(self, show="headings", selectmode="browse", height=4)
        self.tree.grid(row=1, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=2, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.tag_configure("alternate", background=ALTERNATE)

    def reset(self):
        self.groups.clear()
        self.current = None
        self.choice.grid_remove()
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(columns=())

    def add(self, server, tables):
        for number, table in enumerate(tables):
            key = number, table.columns
            rows = [(server, *row) for row in table.rows]
            group = self.groups.setdefault(key, [])
            offset = len(group)
            group.extend(rows)
            if self.current == key:
                self.insert_rows(rows, offset)

        if self.current is None:
            self.show_group(next(iter(self.groups)))
        if len(self.groups) > 1:
            labels = [
                tr("Tabell {0} · {1}", index, ', '.join(columns[:2]))
                for index, (_, columns) in enumerate(self.groups, start=1)
            ]
            self.choice.configure(values=labels)
            self.choice.current(list(self.groups).index(self.current))
            self.choice.grid(row=0, column=0, sticky="w", padx=px(4), pady=px(4))

    def show_selected(self, _event):
        index = self.choice.current()
        if index >= 0:
            self.show_group(list(self.groups)[index])

    def show_group(self, key):
        self.current = key
        labels = ("Server", *key[1])
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(columns=tuple(f"column{index}" for index in range(len(labels))))
        self.column_widths = [self.width(label) for label in labels]
        for index, label in enumerate(labels):
            self.tree.heading(index, text=label, anchor="w")
            self.tree.column(index, minwidth=px(50), width=self.column_widths[index], stretch=False, anchor="w")
        self.insert_rows(self.groups[key], 0)
        self.tree.xview_moveto(0)
        self.tree.yview_moveto(0)

    def insert_rows(self, rows, offset):
        for index, row in enumerate(rows, start=offset):
            self.tree.insert("", "end", values=row, tags=("alternate",) if index % 2 else ())
        if rows:
            for index, values in enumerate(zip(*rows)):
                width = self.width(max(values, key=len))
                if width > self.column_widths[index]:
                    self.tree.column(index, width=width)
                    self.column_widths[index] = width

    @staticmethod
    def width(text):
        return px(max(80, min(320, len(text) * 8 + 22)))
