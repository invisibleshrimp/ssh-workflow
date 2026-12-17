"""Dialog for assigning servers and folders to a workbook or a cell."""
from __future__ import annotations

import tkinter as tk
from collections import defaultdict
from tkinter import ttk

from i18n import tr
from assignments import resolve
from icons import icon_set
from theme import ACCENT, DIM, EDGE, FAINT, ON_ACCENT, SECONDARY, SEMIBOLD, SURFACE, center_window, native_window, px
from ui_actions import TreeHover


class AssignDialog:
    def __init__(self, app, title, subtitle, targets, on_save, *, note="", fallback="valda servrar i sidopanelen används"):
        self.fallback = tr(fallback)
        self.app = app
        self.on_save = on_save
        self.rows = app.host_rows
        self.checked = set()
        for target in targets:
            if target[0] == "server" and target[1] in self.rows:
                self.checked.add(target[1])
            elif target[0] == "folder":
                iid = next((iid for iid, row in self.rows.items() if row.folder == (target[1], target[2])), None)
                if iid:
                    self.checked.add(iid)

        window = self.window = tk.Toplevel(app.root, background=SURFACE)
        native_window(window)
        window.title(title)
        window.transient(app.root)
        center_window(window, app.root, (px(460), px(520)))
        window.minsize(px(360), px(360))
        window.grab_set()
        page = ttk.Frame(window, padding=px(18))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        ttk.Label(page, text=title, style="DialogTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(page, text=subtitle, style="Hint.TLabel", wraplength=px(420), justify="left").grid(
            row=1, column=0, sticky="ew", pady=(px(2), px(12)),
        )

        well = ttk.Frame(page, style="DialogWell.TFrame", padding=px(3))
        well.grid(row=2, column=0, sticky="nsew")
        self.tree = ttk.Treeview(well, show="tree", selectmode="browse", style="Assign.Treeview")
        scrollbar = ttk.Scrollbar(well, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y", padx=(0, px(2)), pady=px(2))
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("folder", foreground=SECONDARY, font=SEMIBOLD)
        self.tree.tag_configure("implied", foreground=DIM)
        self.tree.tag_configure("hover", background="#161c24")
        TreeHover(self.tree)
        icons = icon_set(window)
        gap = (0, px(6))
        self.boxes = {
            "off": icons.get("box", FAINT, pad=gap),
            "on": icons.get("box_checked", ACCENT, second=ON_ACCENT, pad=gap),
            "implied": icons.get("box_implied", EDGE, second=DIM, pad=gap),
        }
        self.fill_tree()
        self.tree.bind("<Button-1>", self.click)
        for key in ("<space>", "<Return>"):
            self.tree.bind(key, lambda _event: self.toggle(self.tree.focus()) or "break")

        if note:
            ttk.Label(page, text=note, style="Hint.TLabel", wraplength=px(420), justify="left").grid(
                row=3, column=0, sticky="ew", pady=(px(8), 0),
            )
        footer = ttk.Frame(page)
        footer.grid(row=4, column=0, sticky="ew", pady=(px(12), 0))
        self.summary = ttk.Label(footer, style="Hint.TLabel")
        self.summary.pack(side="left")
        ttk.Button(footer, text=tr("Spara"), style="Primary.TButton", command=self.save).pack(side="right")
        ttk.Button(footer, text=tr("Avbryt"), command=window.destroy).pack(side="right", padx=(0, px(6)))
        ttk.Button(footer, text=tr("Rensa"), command=self.clear).pack(side="right", padx=(0, px(6)))
        window.bind("<Escape>", lambda _event: window.destroy())
        self.update_summary()
        self.tree.focus_set()

    def fill_tree(self):
        children = defaultdict(list)
        for iid, row in self.rows.items():
            children[row.parent].append(iid)
        for branch in children.values():
            branch.sort(key=lambda iid: (iid in self.app.hosts, self.rows[iid].name.casefold(), iid))
        pending = list(reversed(children[""]))
        while pending:
            iid = pending.pop()
            row = self.rows[iid]
            self.tree.insert(
                row.parent, "end", iid=iid, text=row.name, open=True,
                tags=("folder",) if iid not in self.app.hosts else (),
            )
            pending.extend(reversed(children[iid]))
        self.paint()

    def implied(self, iid):
        parent = self.rows[iid].parent
        while parent:
            if parent in self.checked and parent not in self.app.hosts:
                return True
            parent = self.rows[parent].parent
        return False

    def paint(self):
        for iid in self.rows:
            if not self.tree.exists(iid):
                continue
            implied = self.implied(iid)
            state = "implied" if implied else ("on" if iid in self.checked else "off")
            tags = [tag for tag in self.tree.item(iid, "tags") if tag not in ("implied",)]
            if implied:
                tags.append("implied")
            self.tree.item(iid, image=self.boxes[state], tags=tags)

    def click(self, event):
        iid = self.tree.identify_row(event.y)
        if iid and not self.tree.identify_element(event.x, event.y).endswith("indicator"):
            self.tree.focus(iid)
            self.tree.selection_set(iid)
            self.toggle(iid)
            return "break"
        return None

    def toggle(self, iid):
        if not iid or self.implied(iid):
            return
        self.checked.symmetric_difference_update({iid})
        self.paint()
        self.update_summary()

    def clear(self):
        self.checked.clear()
        self.paint()
        self.update_summary()

    def targets(self):
        result = []
        for iid in self.rows:
            if iid in self.checked and not self.implied(iid):
                if iid in self.app.hosts:
                    result.append(("server", iid))
                else:
                    anchor, path = self.rows[iid].folder
                    result.append(("folder", anchor, path))
        return result

    def update_summary(self):
        count = len(resolve(self.targets(), self.app.hosts, self.rows))
        if not self.checked:
            text = tr("Ingen tilldelning · {0}", self.fallback)
        else:
            text = tr("1 server") if count == 1 else tr("{0} servrar", count)
        self.summary.configure(text=text)

    def save(self):
        self.on_save(tuple(self.targets()))
        self.window.destroy()
