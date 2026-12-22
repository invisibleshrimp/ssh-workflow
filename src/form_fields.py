"""Shared calendar and input widgets for workbooks and quick actions."""
import calendar
import tkinter as tk
from datetime import datetime
from tkinter import ttk

from i18n import tr
from icons import icon_set
from ui_actions import MenuCombobox
from theme import ACCENT_TEXT, MONO, TEXT, WELL, center_window, native_window, px


def modal(parent, title, size):
    owner = parent.winfo_toplevel()
    window = tk.Toplevel(owner)
    native_window(window)
    window.title(title)
    window.transient(owner)
    center_window(window, owner, tuple(px(v) for v in size))
    previous = owner.grab_current()
    window.grab_set()
    window.bind("<Escape>", lambda _: window.destroy())
    if previous:
        def restore(event):
            if event.widget is window and previous.winfo_exists():
                previous.grab_set()
        window.bind("<Destroy>", restore)
    return window


def pick_date(parent, field, timed):
    window = modal(parent, tr("Välj datum"), (420, 425))
    page = ttk.Frame(window, padding=px(16))
    page.pack(fill="both", expand=True)
    try:
        initial = datetime.fromisoformat(field.get())
    except ValueError:
        initial = datetime.now().replace(hour=0, minute=0, second=0)
    current = initial.replace(day=1)
    months = tr("Januari Februari Mars April Maj Juni Juli Augusti September Oktober November December").split()
    title = tk.StringVar()
    clock = tk.StringVar(value=initial.strftime("%H:%M:%S"))
    error = tk.StringVar()

    def choose(day):
        date = current.replace(day=day).date().isoformat()
        if timed:
            try:
                date += " " + datetime.strptime(clock.get(), "%H:%M:%S").strftime("%H:%M:%S")
            except ValueError:
                error.set(tr("Ange tid som TT:MM:SS."))
                return
        field.set(date)
        window.destroy()

    def draw(step):
        nonlocal current
        year, month = divmod(current.month - 1 + step, 12)
        if not 1 <= current.year + year <= 9999:
            return
        current = current.replace(year=current.year + year, month=month + 1)
        title.set(f"{months[current.month - 1]} {current.year}")
        for widget in days.winfo_children():
            widget.destroy()
        for col, label in enumerate(tr("Må Ti On To Fr Lö Sö").split()):
            days.columnconfigure(col, weight=1)
            ttk.Label(days, text=label, anchor="center").grid(row=0, column=col, sticky="ew", pady=px(5))
        for row, week in enumerate(calendar.Calendar().monthdayscalendar(current.year, current.month), 1):
            for col, day in enumerate(week):
                if day:
                    selected = current.replace(day=day).date() == initial.date()
                    ttk.Button(days, text=str(day), width=3, command=lambda d=day: choose(d),
                               style="Compact.Primary.TButton" if selected else "Compact.TButton").grid(
                        row=row, column=col, padx=1, pady=1, sticky="ew")

    bar = ttk.Frame(page)
    bar.pack(fill="x")
    for step, text in [(-1, "‹"), (1, "›")]:
        ttk.Button(bar, text=text, width=3, command=lambda s=step: draw(s)).pack(side="left" if step < 0 else "right")
    ttk.Label(bar, textvariable=title, style="DialogTitle.TLabel").pack()

    def today():
        nonlocal current
        now = datetime.now()
        current = now.replace(day=1)
        draw(0)
        choose(now.day)

    footer = ttk.Frame(page)
    footer.pack(side="bottom", fill="x", pady=(px(6), 0))
    ttk.Button(footer, text=tr("Idag"), style="Compact.TButton", command=today).pack(side="left")
    ttk.Button(footer, text=tr("Avbryt"), style="Compact.TButton", command=window.destroy).pack(side="right")
    if timed:
        line = ttk.Frame(page)
        line.pack(side="bottom", fill="x")
        ttk.Label(line, text=tr("Tid")).pack(side="left")
        ttk.Entry(line, textvariable=clock, width=10).pack(side="left", padx=px(8))
        ttk.Label(line, textvariable=error).pack(side="left")
    days = ttk.Frame(page)
    days.pack(fill="x", pady=px(6))
    draw(0)
    window.focus_set()


def input_field(parent, row, parameter, field, password_buttons=None):
    kind = parameter.kind
    if kind == "checkbox":
        if not field.get():
            field.set("0")
        entry = ttk.Checkbutton(parent, text=tr("Ja"), variable=field, onvalue="1", offvalue="0",
                                style="Page.TCheckbutton")
    elif kind == "dropdown":
        entry = MenuCombobox(parent, textvariable=field, values=parameter.choices, state="readonly", width=33)
    elif kind == "multi":
        entry = ttk.Frame(parent, style="Page.TFrame")
        choices = {v: tk.BooleanVar(value=v in field.get().split(",")) for v in parameter.choices}

        def update():
            field.set(",".join(v for v, state in choices.items() if state.get()))
        for value, state in choices.items():
            ttk.Checkbutton(entry, text=value, variable=state, command=update, style="Page.TCheckbutton").pack(anchor="w")
    elif kind == "textarea":
        entry = tk.Text(parent, height=4, width=35, background=WELL, foreground=TEXT, insertbackground=TEXT,
                        font=MONO, wrap="word", borderwidth=0, padx=px(6), pady=px(6))
        entry.insert("1.0", field.get())

        def update_text(_):
            if entry.edit_modified():
                field.set(entry.get("1.0", "end-1c"))
                entry.edit_modified(False)
        entry.bind("<<Modified>>", update_text)
        entry.edit_modified(False)
    else:
        entry = ttk.Entry(parent, textvariable=field, width=34, show="•" if parameter.is_password else "")
        if parameter.is_password and password_buttons:
            password_buttons(row, field, entry)
        calendar_kind = parameter.calendar_kind
        if calendar_kind:
            def open_calendar(_event=None):
                pick_date(parent, field, calendar_kind == "datetime")
                return "break"

            entry.bind("<Double-Button-1>", open_calendar)
            entry.bind("<Alt-Down>", open_calendar)
            ttk.Button(parent, text=tr("Välj datum"), style="Compact.TButton", command=open_calendar,
                       image=icon_set(parent._root()).get("calendar", ACCENT_TEXT, pad=(0, px(5))),
                       compound="left").grid(row=row, column=1, padx=px(5), pady=(px(4), px(12)))
    entry.grid(row=row, column=0, sticky="ew", pady=(px(4), px(12)))
    return entry


def scroll_area(parent):
    outer = ttk.Frame(parent, style="Page.TFrame")
    outer.pack(fill="both", expand=True)
    canvas = tk.Canvas(outer, background=ttk.Style().lookup("Page.TFrame", "background"), highlightthickness=0)
    scroll = ttk.Scrollbar(outer, command=canvas.yview)
    scroll.pack(side="right", fill="y")
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    body = ttk.Frame(canvas, style="Page.TFrame")
    item = canvas.create_window(0, 0, window=body, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
    body.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))

    def wheel(event):
        if str(event.widget).startswith(str(body) + ".") and not isinstance(event.widget, (tk.Text, ttk.Combobox)):
            canvas.yview_scroll(-int(event.delta / 120), "units")
    owner = parent.winfo_toplevel()
    binding = owner.bind("<MouseWheel>", wheel, add="+")
    canvas.bind("<Destroy>", lambda _: owner.unbind("<MouseWheel>", binding))
    return body
