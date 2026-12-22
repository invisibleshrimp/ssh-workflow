"""Date fields in runnable workbook cells. Only validated ISO values reach a command."""
import re
import tkinter as tk
from dataclasses import replace
from tkinter import ttk

from form_fields import input_field, modal, scroll_area
from i18n import tr
from quick_actions import QuickParameter
from theme import ERROR_TEXT, px


TOKEN = re.compile(r"\{\{ssh:(date|datetime):([\w -]{1,60})\}\}")


def insert_date(editor):
    window = modal(editor.window, tr("Infoga datum"), (460, 315))
    selection = editor.text.tag_ranges("sel")
    body = ttk.Frame(window, padding=px(16))
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=1)
    name = tk.StringVar(value=tr("Datum"))
    value = tk.StringVar()
    timed = tk.BooleanVar()
    error = tk.StringVar()
    ttk.Label(body, text=tr("Fältnamn"), style="Field.TLabel").grid(row=0, column=0, sticky="w")
    label = ttk.Entry(body, textvariable=name)
    label.grid(row=1, column=0, columnspan=2, sticky="ew", pady=px(5))
    label.selection_range(0, "end")
    label.focus_set()

    def parameter():
        return QuickParameter("day", name.get().strip(), "datetime" if timed.get() else "date")

    def draw():
        for widget in body.grid_slaves(row=4):
            widget.destroy()
        if not timed.get() and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", value.get()):
            value.set(value.get().partition(" ")[0])
        input_field(body, 4, parameter(), value)

    def insert(fixed):
        if fixed:
            try:
                text = parameter().normalize(value.get())
            except ValueError as exc:
                error.set(str(exc))
                return
        else:
            text = "{{ssh:" + parameter().kind + ":" + name.get().strip() + "}}"
            if not TOKEN.fullmatch(text):
                error.set(tr("Använd 1–60 bokstäver, siffror, mellanslag, - eller _."))
                return
        window.destroy()
        if selection:
            editor.text.delete(*selection)
            editor.text.mark_set("insert", selection[0])
        editor.text.insert("insert", text)
        editor.text.focus_set()

    ttk.Checkbutton(body, text=tr("Datum och tid"), variable=timed, command=draw).grid(row=2, column=0, sticky="w")
    ttk.Button(body, text=tr("Fråga vid körning"), style="Primary.TButton",
               command=lambda: insert(False)).grid(row=2, column=1, sticky="e")
    ttk.Label(body, text=tr("Eller välj ett fast datum"), style="Field.TLabel").grid(
        row=3, column=0, columnspan=2, sticky="w", pady=(px(12), 0))
    if selection:
        value.set(editor.text.get(*selection).strip())
        timed.set(len(value.get()) == 19)
    draw()
    ttk.Button(body, text=tr("Infoga fast datum"), command=lambda: insert(True)).grid(row=5, column=0, sticky="w")
    ttk.Button(body, text=tr("Avbryt"), command=window.destroy).grid(row=5, column=1, sticky="e")
    ttk.Label(body, textvariable=error, foreground=ERROR_TEXT, wraplength=px(395)).grid(
        row=6, column=0, columnspan=2, sticky="w")


def ask_dates(parent, plan):
    fields = {}
    seen = set()
    for book, check, _, _ in plan:
        if (book, check.number) in seen:
            continue
        seen.add((book, check.number))
        for match in TOKEN.finditer(check.source):
            kind, label = match.groups()
            fields[book, match[0]] = QuickParameter("day", label, kind)
    if not fields:
        return {}
    window = modal(parent, tr("Välj datum"), (520, min(520, 155 + 92 * len(fields))))
    footer = ttk.Frame(window, padding=px(12))
    footer.pack(side="bottom", fill="x")
    body = scroll_area(window)
    body.columnconfigure(0, weight=1)
    inputs = {}
    result = {}
    error = tk.StringVar()
    for i, (key, parameter) in enumerate(fields.items()):
        fmt = tr(" (ÅÅÅÅ-MM-DD TT:MM:SS)") if parameter.is_datetime else tr(" (ÅÅÅÅ-MM-DD)")
        ttk.Label(body, text=f"{key[0].stem} · {parameter.label}{fmt}", style="PageField.TLabel",
                  wraplength=px(455)).grid(row=2*i, column=0, columnspan=2, sticky="w", padx=px(6))
        field = tk.StringVar()
        entry = input_field(body, 2*i+1, parameter, field)
        inputs[key] = (field, entry)
        if i == 0:
            entry.focus_set()

    def accept():
        for key, (field, entry) in inputs.items():
            try:
                result[key] = fields[key].normalize(field.get())
            except ValueError as exc:
                error.set(str(exc))
                entry.focus_set()
                return
        window.destroy()

    ttk.Button(footer, text=tr("Granska körning"), command=accept, style="Primary.TButton").pack(side="right")
    ttk.Button(footer, text=tr("Avbryt"), command=window.destroy).pack(side="right", padx=px(5))
    ttk.Label(footer, textvariable=error, foreground=ERROR_TEXT, wraplength=px(200)).pack(side="left")
    parent.wait_window(window)
    return result if len(result) == len(fields) else None


def summary(values):
    return "".join(f"{book.stem} · {TOKEN.fullmatch(token)[2]} = {value}\n"
                   for (book, token), value in values.items())


def bind_dates(book, check, values):
    if not values:
        return check
    return replace(check, source=TOKEN.sub(lambda m: values[book, m[0]], check.source))
