"""Question, error and information dialogs in the app's own theme.

Drop-in replacements for ``tkinter.messagebox.askyesno``, ``showerror`` and ``showinfo``:
same names and arguments, but drawn like the rest of the app instead of as Windows boxes.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from i18n import tr
from icons import icon_set
from theme import ACCENT_TEXT, ERROR, INFO, SURFACE, WARNING, center_window, native_window, px

KINDS = {
    "question": ("info", ACCENT_TEXT),
    "warning": ("warning", WARNING),
    "error": ("warning", ERROR),
    "info": ("info", INFO),
}


def _owner(parent):
    if parent is None:
        parent = tk._get_default_root(tr("visa en dialogruta"))
    return parent.winfo_toplevel()


def _show(title, message, *, parent, kind, buttons):
    """Modal themed dialog; ``buttons`` is a list of (label, value, primary). Returns the chosen value."""
    owner = _owner(parent)
    dialog = tk.Toplevel(owner, background=SURFACE)
    native_window(dialog)
    dialog.withdraw()
    dialog.title(title)
    if owner.winfo_viewable():
        dialog.transient(owner)
    dialog.resizable(False, False)
    # Anything but an explicit choice (Esc, closing the window, the app going away) means "no".
    result = [buttons[0][1] if kind == "question" else None]

    page = ttk.Frame(dialog, padding=px(20))
    page.pack(fill="both", expand=True)
    page.columnconfigure(1, weight=1)
    icon_name, color = KINDS[kind]
    image = icon_set(dialog).get(icon_name, color, size=px(22))
    ttk.Label(page, image=image).grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, px(14)), pady=(px(1), 0))
    ttk.Label(page, text=title, style="DialogTitle.TLabel").grid(row=0, column=1, sticky="w")
    ttk.Label(page, text=message, wraplength=px(440), justify="left").grid(
        row=1, column=1, sticky="w", pady=(px(6), 0),
    )
    footer = ttk.Frame(page)
    footer.grid(row=2, column=0, columnspan=2, sticky="e", pady=(px(18), 0))

    def choose(value):
        result[0] = value
        dialog.destroy()

    default = None
    for label, value, primary in buttons:
        button = ttk.Button(
            footer, text=label, style="Primary.TButton" if primary else "TButton",
            command=lambda value=value: choose(value),
        )
        button.pack(side="left", padx=(px(6), 0))
        if primary:
            default = button
    cancel_value = buttons[0][1] if kind == "question" else None
    dialog.bind("<Escape>", lambda _event: choose(cancel_value))
    dialog.bind("<Return>", lambda _event: default.invoke() if default else None)
    dialog.protocol("WM_DELETE_WINDOW", lambda: choose(cancel_value))

    center_window(dialog, owner)
    dialog.grab_set()
    if default is not None:
        default.focus_set()
    dialog.wait_window()
    return result[0]


def askyesno(title, message, *, parent=None, **_options):
    """Ja/Nej question. Enter answers Ja, Esc or closing the window answers Nej."""
    if "plan" in _options:
        from run_review import review
        return review(parent, title, message, _options["plan"], _options["risks"])
    if _options.get("destructive"):
        return bool(_show(title, message, parent=parent, kind="question",
                          buttons=[(tr("Avbryt"), False, True), (tr("Ta bort"), True, False)]))
    return bool(_show(title, message, parent=parent, kind="question",
                      buttons=[(tr("Nej"), False, False), (tr("Ja"), True, True)]))


def showerror(title, message, *, parent=None, **_options):
    _show(title, message, parent=parent, kind="error", buttons=[("OK", None, True)])


def showwarning(title, message, *, parent=None, **_options):
    _show(title, message, parent=parent, kind="warning", buttons=[("OK", None, True)])


def showinfo(title, message, *, parent=None, **_options):
    _show(title, message, parent=parent, kind="info", buttons=[("OK", None, True)])
