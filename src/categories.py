"""Categories for workbooks and quick actions, for example DRIFT or PRIVAT.

Workbook categories are stored in settings.json ("book_categories", keyed by file path);
quick action categories are stored with each action in quick_actions.json.
The sidebar filter shows all items, one category, or the items without a category.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from i18n import tr
from ssh_core import read_json
from theme import SURFACE, center_window, native_window, px

ALL = "Alla kategorier"
NONE = "Utan kategori"


def load_book_categories(path):
    try:
        data = read_json(path).get("book_categories", {}) if path.is_file() else {}
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(book): name.strip() for book, name in data.items() if isinstance(name, str) and name.strip()}


def clean(name):
    name = " ".join(str(name).split())
    if name in (ALL, NONE):
        return ""
    return name[:40]


def matches(category, choice):
    if choice in ("", ALL):
        return True
    if choice == NONE:
        return not category
    return category == choice


def ask_category(parent, what, current, existing):
    """Themed dialog: choose an existing category or type a new one. Returns None on cancel, "" for none."""
    owner = parent.winfo_toplevel()
    dialog = tk.Toplevel(owner, background=SURFACE)
    native_window(dialog)
    dialog.withdraw()
    dialog.title(tr("Kategori"))
    dialog.transient(owner)
    dialog.resizable(False, False)
    result = []
    form = ttk.Frame(dialog, padding=px(20))
    form.pack(fill="both", expand=True)
    form.columnconfigure(0, weight=1)
    ttk.Label(form, text=tr("Kategori"), style="DialogTitle.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(
        form, text=tr("{0}\nVälj en befintlig kategori eller skriv ett nytt namn, till exempel DRIFT eller PRIVAT.", what),
        style="Hint.TLabel", wraplength=px(360), justify="left",
    ).grid(row=1, column=0, sticky="w", pady=(px(4), px(12)))
    value = tk.StringVar(dialog, value=current)
    box = ttk.Combobox(form, textvariable=value, values=sorted(existing, key=str.casefold), width=34)
    box.grid(row=2, column=0, sticky="ew")
    buttons = ttk.Frame(form)
    buttons.grid(row=3, column=0, sticky="ew", pady=(px(16), 0))

    def accept(_event=None):
        result.append(clean(value.get()))
        dialog.destroy()

    def clear():
        result.append("")
        dialog.destroy()

    ttk.Button(buttons, text=tr("Ingen kategori"), command=clear).pack(side="left")
    ttk.Button(buttons, text="OK", style="Primary.TButton", command=accept).pack(side="right")
    ttk.Button(buttons, text=tr("Avbryt"), command=dialog.destroy).pack(side="right", padx=(0, px(6)))
    box.bind("<Return>", accept)
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    center_window(dialog, owner)
    dialog.grab_set()
    box.focus_force()
    box.selection_range(0, "end")
    owner.wait_window(dialog)
    return result[0] if result else None
