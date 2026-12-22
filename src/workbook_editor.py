from __future__ import annotations

import json
import ntpath
import re
import tempfile
import tkinter as tk
from copy import deepcopy
from pathlib import Path, PureWindowsPath
from tkinter import filedialog, ttk

from i18n import tr
import dialogs
from item_icons import IconField
from ssh_core import parse_checks
from workbook_dates import insert_date
from theme import ALTERNATE, MONO, SELECTED, SELECT_TEXT, SURFACE, TEXT, WELL, center_window, native_window, px
from ui_actions import MenuCombobox, bind_row_menu


CELL_TYPES = {
    "Shell (SSH)": (2, "shellscript"),
    "Markdown": (1, "markdown"),
    "Python (SSH)": (2, "python"),
    "JavaScript (SSH)": (2, "javascript"),
    "Perl (SSH)": (2, "perl"),
    "PHP (SSH)": (2, "php"),
    "Text med #!": (2, "plaintext"),
}
TYPE_LABELS = {kind_language: label for label, kind_language in CELL_TYPES.items()}


def workbook_filename(text):
    name = text.strip()
    if name.casefold().endswith(".sshbook"):
        name = name[:-len(".sshbook")]
    if not name or name in (".", "..") or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise ValueError(tr("Ange ett giltigt namn på arbetsboken."))
    filename = name + ".sshbook"
    if hasattr(ntpath, "isreserved"):
        reserved = ntpath.isreserved(filename)
    else:
        reserved = PureWindowsPath(filename).is_reserved()
    if reserved:
        raise ValueError(tr("Välj ett annat namn på arbetsboken."))
    return filename


def save_workbook(path, data, original=None):
    if original is not None:
        try:
            current = path.read_bytes()
        except FileNotFoundError:
            current = None
        if current != original:
            raise ValueError(tr("Arbetsboken har ändrats på disk. Spara som en ny fil eller öppna arbetsboken igen."))
        if data == original:
            return

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        if original is None:
            try:
                # On Windows rename fails if the destination already exists.
                temporary.rename(path)
            except FileExistsError:
                raise ValueError(tr("En arbetsbok med det namnet finns redan. Välj ett nytt namn.")) from None
        else:
            if path.read_bytes() != original:
                raise ValueError(tr("Arbetsboken har ändrats på disk. Spara som en ny fil eller öppna arbetsboken igen."))
            temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class WorkbookEditor:
    def __init__(self, parent, directory, path, on_saved, *, template=None, suggested_name="", icon=None,
                 icon_copied=False, risk=""):
        self.directory = directory
        self.path = path.resolve() if path else None
        self.on_saved = on_saved
        self.original = self.path.read_bytes() if self.path else None
        original_cells = template.read_bytes() if template else self.original
        self.cells = (
            json.loads(original_cells.decode("utf-8-sig")) if original_cells is not None
            else [self.new_cell("Shell (SSH)")]
        )
        self.initial_name = suggested_name
        # Keep the original cell objects alive so their identities can map old numbers to new ones on save.
        self.origin_cells = list(self.cells) if self.path else []
        self.origins = {id(cell): number for number, cell in enumerate(self.origin_cells, 1)}
        parse_checks(self.cells)
        self.saved_cells = deepcopy(self.cells)
        self.current = None
        self.shown_source = ""
        self.shown_type = ""

        window = self.window = tk.Toplevel(parent, background=SURFACE)
        native_window(window)
        window.title(path.name if path else tr("Ny arbetsbok"))
        center_window(window, parent, (810, 540))
        window.minsize(690, 440)
        window.transient(parent)
        window.grab_set()
        window.protocol("WM_DELETE_WINDOW", self.close)

        page = ttk.Frame(window, padding=16)
        page.pack(fill="both", expand=True)
        page.rowconfigure(1, weight=1)
        page.columnconfigure(1, weight=1)
        self.name = None
        if path is None:
            header = ttk.Frame(page)
            header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
            header.columnconfigure(1, weight=1)
            ttk.Label(header, text=tr("Arbetsbokens namn")).grid(row=0, column=0, padx=(0, 12))
            self.name = ttk.Entry(header)
            self.name.grid(row=0, column=1, sticky="ew")
            self.name.insert(0, suggested_name)

        left = ttk.Frame(page, padding=(0, 0, 12, 0))
        left.grid(row=1, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        ttk.Label(left, text=tr("Celler"), style="Field.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.list = ttk.Treeview(left, show="tree", selectmode="browse", height=7)
        self.list.column("#0", width=236, minwidth=210)
        self.list.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(left, orient="vertical", command=self.list.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.list.configure(yscrollcommand=scrollbar.set)
        self.list.bind("<<TreeviewSelect>>", self.select_cell)
        bind_row_menu(self.list, self.cell_menu)
        self.list.tag_configure("alternate", background=ALTERNATE)

        add = ttk.Frame(left)
        add.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Button(add, text=tr("+ Kommando"), command=lambda: self.add_cell("Shell (SSH)")).pack(side="left", padx=(0, 6))
        ttk.Button(add, text=tr("+ Text"), command=lambda: self.add_cell("Markdown")).pack(side="left")
        order = ttk.Frame(left)
        order.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.up = ttk.Button(order, text=tr("Flytta upp"), command=lambda: self.move_cell(-1))
        self.down = ttk.Button(order, text=tr("Flytta ned"), command=lambda: self.move_cell(1))
        self.remove = ttk.Button(order, text=tr("Ta bort"), command=self.remove_cell, style="Danger.TButton")
        for button in (self.up, self.down, self.remove):
            button.pack(side="left", padx=(0, 4))

        right = ttk.Frame(page)
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        options = ttk.Frame(right)
        options.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(options, text=tr("Celltyp"), style="Field.TLabel").pack(side="left", padx=(0, 8))
        self.type_picker = MenuCombobox(options, state="readonly", width=22)
        self.type_picker.pack(side="left")
        self.insert_date = ttk.Button(options, text=tr("Infoga datum"), style="Compact.TButton",
                                      command=lambda: insert_date(self))
        self.insert_date.pack(side="right")
        well = ttk.Frame(right, style="DialogWell.TFrame", padding=3)
        well.grid(row=1, column=0, sticky="nsew")
        self.text = tk.Text(
            well, width=1, height=1, wrap="word", undo=True, background=WELL, foreground=TEXT,
            insertbackground=TEXT, selectbackground=SELECTED, selectforeground=SELECT_TEXT,
            font=MONO, borderwidth=0, highlightthickness=0, padx=10, pady=8, spacing1=1, spacing3=1,
        )
        self.text.pack(side="left", fill="both", expand=True, padx=(2, 0))
        scrollbar = ttk.Scrollbar(well, orient="vertical", command=self.text.yview)
        scrollbar.pack(side="right", fill="y", padx=2, pady=3)
        self.text.configure(yscrollcommand=scrollbar.set)

        actions = ttk.Frame(page)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(13, 0))
        ttk.Button(actions, text=tr("Avbryt"), command=self.close).pack(side="left")
        ttk.Label(actions, text=tr("Ikon"), style="Field.TLabel").pack(side="left", padx=(px(18), px(8)))
        self.icon_field = IconField(actions, tr("Arbetsbok: {0}", path.stem if path else 'ny'), icon, "book")
        self.icon_field.pack(side="left")
        from run_review import risk_picker
        classification = ttk.Frame(page)
        classification.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        actions.grid_configure(row=3)
        self.get_risk = risk_picker(classification, risk)
        self.original_risk = risk
        if icon_copied and icon:
            self.icon_field.value = icon  # A copy starts with the original's icon.
        ttk.Button(actions, text=tr("Spara"), command=self.save, style="Primary.TButton").pack(side="right")
        ttk.Button(actions, text=tr("Spara som…"), command=self.save_as).pack(side="right", padx=(0, 6))
        window.bind("<Control-s>", self.save_shortcut)
        self.render_cells(0 if self.cells else None)
        if self.name is not None:
            self.name.focus_set()
        elif self.cells:
            self.text.focus_set()

    @staticmethod
    def new_cell(label):
        kind, language = CELL_TYPES[label]
        return {"kind": kind, "language": language, "value": "", "metadata": {}}

    def label(self, cell):
        kind = cell["kind"]
        language = cell.get("language")
        label = TYPE_LABELS.get((kind, language))
        return tr(label) if label else str(language or tr("Textcell"))

    def cell_title(self, index):
        cell = self.cells[index]
        sample = next((line.strip() for line in str(cell.get("value", "")).splitlines() if line.strip()), "")
        label = self.label(cell)
        return f"{index + 1} · {sample[:45] or label}"

    def commit(self):
        if self.current is None:
            return
        cell = self.cells[self.current]
        source = self.text.get("1.0", "end-1c")
        label = self.type_picker.get()
        if source != self.shown_source:
            cell["value"] = source
            self.shown_source = source
        if label != self.shown_type:
            cell["kind"], cell["language"] = next(kind for name, kind in CELL_TYPES.items() if tr(name) == label)
            self.shown_type = label
        self.list.item(str(self.current), text=self.cell_title(self.current))

    def show_cell(self, index):
        self.current = index
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if index is None:
            self.shown_source = self.shown_type = ""
            self.type_picker.set("")
            self.type_picker.configure(state="disabled")
            self.text.configure(state="disabled")
        else:
            cell = self.cells[index]
            value = cell.get("value", "")
            self.shown_source = value if isinstance(value, str) else ""
            self.text.insert("1.0", self.shown_source)
            self.text.edit_reset()
            self.shown_type = self.label(cell)
            options = [tr(label) for label in CELL_TYPES]
            if self.shown_type not in options:
                options.append(self.shown_type)
            self.type_picker.configure(state="readonly", values=options)
            self.type_picker.set(self.shown_type)
        self.up.configure(state="normal" if index is not None and index > 0 else "disabled")
        self.down.configure(state="normal" if index is not None and index < len(self.cells) - 1 else "disabled")
        self.insert_date.configure(state="normal" if index is not None else "disabled")
        self.remove.configure(state="normal" if index is not None else "disabled")

    def render_cells(self, index):
        self.list.delete(*self.list.get_children())
        for number in range(len(self.cells)):
            self.list.insert(
                "", "end", iid=str(number), text=self.cell_title(number),
                tags=("alternate",) if number % 2 else (),
            )
        if index is not None:
            self.list.selection_set(str(index))
            self.list.see(str(index))
        self.show_cell(index)

    def select_cell(self, _event):
        selected = self.list.selection()
        index = int(selected[0]) if selected else None
        if index != self.current:
            self.commit()
            self.show_cell(index)

    def cell_menu(self, menu, iid):
        self.select_cell(None)
        index = int(iid)
        menu.add_command(label=tr("Duplicera"), icon="copy", command=self.duplicate_cell)
        menu.add_command(
            label=tr("Flytta upp"), icon="up", command=lambda: self.move_cell(-1), state="normal" if index > 0 else "disabled"
        )
        menu.add_command(
            label=tr("Flytta ned"), icon="down", command=lambda: self.move_cell(1),
            state="normal" if index < len(self.cells) - 1 else "disabled",
        )
        menu.add_separator()
        menu.add_command(label=tr("Ta bort"), icon="remove", shortcut="Delete", command=self.remove_cell)

    def focus_cell(self, number):
        index = number - 1
        if not 0 <= index < len(self.cells):
            return False
        self.list.selection_set(str(index))
        self.select_cell(None)
        self.list.see(str(index))
        self.text.focus_set()
        return True

    def duplicate_cell(self):
        if self.current is not None:
            self.commit()
            index = self.current + 1
            self.cells.insert(index, deepcopy(self.cells[self.current]))
            self.render_cells(index)

    def add_cell(self, label):
        self.commit()
        self.cells.append(self.new_cell(label))
        self.render_cells(len(self.cells) - 1)
        self.text.focus_set()

    def move_cell(self, offset):
        index = self.current
        if index is not None and 0 <= index + offset < len(self.cells):
            self.commit()
            self.cells[index + offset], self.cells[index] = self.cells[index], self.cells[index + offset]
            self.render_cells(index + offset)

    def remove_cell(self):
        if self.current is None:
            return
        index = self.current
        self.cells.pop(index)
        self.render_cells(min(index, len(self.cells) - 1) if self.cells else None)

    def close(self):
        self.commit()
        named = self.name is not None and self.name.get().strip() != self.initial_name
        if self.cells != self.saved_cells or named or self.get_risk() != self.original_risk:
            if not dialogs.askyesno(tr("Stäng arbetsboken"), tr("Stäng utan att spara ändringarna?"), parent=self.window):
                return
        self.window.destroy()

    def save_shortcut(self, _event):
        self.save()
        return "break"

    def save(self):
        try:
            path = self.path or self.directory / workbook_filename(self.name.get())
            self.persist(path)
        except (OSError, ValueError) as error:
            dialogs.showerror(tr("Kunde inte spara arbetsboken"), str(error), parent=self.window)

    def save_as(self):
        path = filedialog.asksaveasfilename(
            parent=self.window, title=tr("Spara arbetsbok som"),
            initialfile=self.path.name if self.path else self.name.get().strip(),
            initialdir=str(self.directory if self.directory.is_dir() else self.directory.parent),
            defaultextension=".sshbook", filetypes=[(tr("SSH Workflow-arbetsbok"), "*.sshbook")],
            confirmoverwrite=False,
        )
        if path:
            try:
                target = Path(path)
                if target.suffix.casefold() != ".sshbook":
                    raise ValueError(tr("Välj ett filnamn som slutar på .sshbook."))
                self.persist(target)
            except (OSError, ValueError) as error:
                dialogs.showerror(tr("Kunde inte spara arbetsboken"), str(error), parent=self.window)

    def persist(self, path):
        self.commit()
        parse_checks(self.cells)
        target = path.resolve()
        original = self.original if target == self.path else None
        if self.original is not None and self.cells == self.saved_cells:
            data = self.original
        else:
            data = (json.dumps(self.cells, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        save_workbook(target, data, original)
        self.path = target
        self.original = data
        self.saved_cells = deepcopy(self.cells)
        try:
            numbers = {
                self.origins[id(cell)]: number for number, cell in enumerate(self.cells, 1) if id(cell) in self.origins
            }
            self.on_saved(target, numbers)
        except (OSError, ValueError) as error:
            raise ValueError(tr("Filen sparades men listan kunde inte uppdateras.\n{0}\n\n{1}", target, error)) from error
        self.window.destroy()
