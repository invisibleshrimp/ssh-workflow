from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from tkinter import ttk

from i18n import tr
from ui_actions import MenuCombobox
from quick_actions import FIELD_TYPES, QuickParameter, format_parameters, parse_parameters
from form_fields import input_field, modal, scroll_area
from run_review import risk_picker
from theme import MONO, SELECTED, SELECT_TEXT, SURFACE, TEXT, WELL, center_window, native_window, px
from item_icons import IconField
from ui_actions import Tooltip


def code_box(parent, *, height, wrap="none"):
    """A text area in the app's dialog style: dark well, no light border, inner padding."""
    well = ttk.Frame(parent, style="DialogWell.TFrame", padding=px(3))
    box = tk.Text(
        well, height=height, width=1, wrap=wrap, font=MONO, background=WELL, foreground=TEXT,
        insertbackground=TEXT, selectbackground=SELECTED, selectforeground=SELECT_TEXT, borderwidth=0,
        highlightthickness=0, padx=px(8), pady=px(6), undo=True,
    )
    return well, box


class QuickActionDialog:
    def __init__(self, parent, action, save):
        window = tk.Toplevel(parent, background=SURFACE)
        native_window(window)
        heading = tr("Redigera snabbåtgärd") if action.title else tr("Ny snabbåtgärd")
        window.title(heading)
        window.transient(parent)
        center_window(window, parent, (px(790), px(710)))
        window.minsize(px(690), px(610))
        window.grab_set()
        page = ttk.Frame(window, padding=px(18))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(7, weight=1)

        title = tk.StringVar(value=action.title)
        empty_is_no_match = tk.BooleanVar(value=action.empty_is_no_match)
        ttk.Label(page, text=heading, style="DialogTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, px(12)))
        ttk.Label(page, text=tr("Namn"), style="Field.TLabel").grid(row=1, column=0, sticky="w")
        name_entry = ttk.Entry(page, textvariable=title)
        name_entry.grid(row=2, column=0, sticky="ew", pady=(px(4), px(12)))

        fields = FieldEditor(page, action.parameters, code_box)
        fields.grid(row=5, column=0, sticky="ew", pady=(0, px(10)))

        ttk.Label(page, text=tr("Skript"), style="Field.TLabel").grid(row=6, column=0, sticky="nw")
        code_well, code = code_box(page, height=8)
        code_well.grid(row=7, column=0, sticky="nsew", pady=(px(4), 0))
        code_well.columnconfigure(0, weight=1)
        code_well.rowconfigure(0, weight=1)
        code.grid(row=0, column=0, sticky="nsew")
        code.insert("1.0", action.source)
        vertical = ttk.Scrollbar(code_well, orient="vertical", command=code.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(code_well, orient="horizontal", command=code.xview)
        def horizontal_range(first, last):
            horizontal.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                horizontal.grid_remove()
            else:
                horizontal.grid(row=1, column=0, sticky="ew")

        code.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal_range)
        ttk.Label(
            page, style="Hint.TLabel", wraplength=px(620), justify="left",
            text=tr('Använd fälten som variabler, till exempel "$username". En värdregel (#@) på första raden '
                 "väljer vilka servrar åtgärden körs på."),
        ).grid(row=8, column=0, sticky="ew", pady=(px(4), 0))

        empty_box = ttk.Checkbutton(
            page, text=tr("Visa ”Hittades inte” när åtgärden inte ger någon utskrift"), variable=empty_is_no_match,
        )
        empty_box.grid(row=9, column=0, sticky="w", pady=(px(10), 0))
        icon_row = ttk.Frame(page)
        icon_row.grid(row=10, column=0, sticky="w", pady=(px(10), 0))
        ttk.Label(icon_row, text=tr("Ikon"), style="Field.TLabel").pack(side="left", padx=(0, px(10)))
        icon_field = IconField(icon_row, tr("Snabbåtgärd: {0}", action.title or 'ny'),
                               (action.icon, action.color) if action.icon else None, "bolt")
        icon_field.pack(side="left")
        Tooltip(empty_box, tr("Bra för uppslag: en server utan träff visas som Hittades inte i stället för Godkänd."))

        get_risk = risk_picker(icon_row, action.risk)
        fields.insert_variable = lambda name: code.insert("insert", '"$' + name + '"')

        def commit():
            name = title.get().strip()
            if not name:
                raise ValueError(tr("Ange ett namn för snabbåtgärden."))
            updated = replace(
                action, title=name, source=code.get("1.0", "end-1c"),
                parameters=fields.values(), risk=get_risk(),
                empty_is_no_match=empty_is_no_match.get(),
                **({"icon": icon_field.value[0], "color": icon_field.value[1]} if icon_field.value is not None else {}),
            )
            updated.check()
            save(updated)
            window.destroy()

        footer = ttk.Frame(page)
        footer.grid(row=11, column=0, sticky="ew", pady=(px(14), 0))
        ttk.Button(footer, text=tr("Spara"), style="Primary.TButton", command=commit).pack(side="right")
        ttk.Button(footer, text=tr("Avbryt"), command=window.destroy).pack(side="right", padx=(0, px(6)))
        window.bind("<Escape>", lambda _event: window.destroy())
        name_entry.focus_set()


class FieldEditor(ttk.Frame):
    def __init__(self, parent, parameters, box):
        super().__init__(parent)
        self.parameters = list(parameters)
        self.types = [tr("Automatisk"), tr("Text"), tr("Lösenord"), tr("Datum"), tr("Datum och tid"),
                      tr("Rullista"), tr("Kryssruta"), tr("Nummer"), tr("Flerval"), tr("Flerradig text"), tr("E-post")]
        self.bar = ttk.Frame(self)
        self.bar.pack(fill="x", pady=(0, px(5)))
        ttk.Label(self.bar, text=tr("Fält att fylla i"), style="Field.TLabel").pack(side="left")
        self.toggle = ttk.Button(self.bar, text=tr("Manuellt"), command=self.switch, style="Compact.TButton")
        self.toggle.pack(side="right")
        ttk.Button(self.bar, text=tr("Förhandsgranska"), command=self.preview,
                   style="Compact.TButton").pack(side="right", padx=px(5))
        self.raw, self.text = box(self, height=6)
        self.visual = ttk.Frame(self)
        self.visual.pack(fill="x")
        self.tree = ttk.Treeview(self.visual, columns=("name", "type", "required"), height=4, selectmode="browse")
        for col, label, width in zip(("#0", "name", "type", "required"),
                                     (tr("Etikett"), tr("Variabel"), tr("Typ"), tr("Obligatoriskt")), (185, 140, 120, 110)):
            self.tree.heading(col, text=label, anchor="w")
            self.tree.column(col, width=px(width))
        bar = ttk.Frame(self.visual)
        bar.pack(side="bottom", fill="x", pady=(px(4), 0))
        scroll = ttk.Scrollbar(self.visual, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="x", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.edit() if self.tree.identify_row(e.y) else None)
        self.empty = ttk.Label(self.tree, text=tr("Inga fält"), background=WELL, style="Hint.TLabel")
        self.tree.bind("<<TreeviewSelect>>", self.update_buttons)
        ttk.Button(bar, text="+ " + tr("Lägg till"), command=lambda: self.edit(True),
                   style="Compact.TButton").pack(side="left", padx=(0, px(4)))
        self.field_buttons = {}
        for label, fn in [(tr("Redigera…"), self.edit),
                          ("↑", lambda: self.move(-1)), ("↓", lambda: self.move(1)),
                          (tr("Ta bort"), lambda: self.move(0)), (tr("Infoga variabel"), self.insert)]:
            button = ttk.Button(bar, text=label, command=fn, style="Compact.TButton",
                                width=3 if len(label) == 1 else -1)
            button.pack(side="left", padx=(0, px(4)))
            self.field_buttons[label] = button
        self.draw(0)

    def update_buttons(self, _event=None):
        selection = self.tree.selection()
        for label, button in self.field_buttons.items():
            enabled = bool(selection)
            if enabled and label in ("↑", "↓"):
                neighbor = self.tree.prev if label == "↑" else self.tree.next
                enabled = bool(neighbor(selection[0]))
            button.configure(state="normal" if enabled else "disabled")

    def draw(self, selected):
        self.tree.delete(*self.tree.get_children())
        for i, p in enumerate(self.parameters):
            kind = "password" if p.is_password else p.kind
            self.tree.insert("", "end", iid=str(i), text=p.label, values=(
                p.name, self.types[FIELD_TYPES.index(kind)], tr("Ja") if p.required else tr("Nej")))
        if self.parameters:
            row = str(min(selected, len(self.parameters) - 1))
            self.tree.selection_set(row)
            self.tree.see(row)
            self.empty.place_forget()
        else:
            self.empty.place(relx=.5, rely=.6, anchor="center")
        self.update_buttons()

    def values(self):
        if self.raw.winfo_manager():
            return parse_parameters(self.text.get("1.0", "end-1c"))
        return tuple(self.parameters)

    def switch(self):
        if self.raw.winfo_manager():
            self.parameters = list(self.values())
            self.raw.pack_forget()
            self.visual.pack(fill="x")
            self.toggle.configure(text=tr("Manuellt"))
            self.draw(0)
        else:
            self.text.delete("1.0", "end")
            self.text.insert("1.0", format_parameters(self.parameters))
            self.visual.pack_forget()
            self.raw.pack(fill="x")
            self.toggle.configure(text=tr("Visuellt"))

    def insert(self):
        if self.tree.selection():
            self.insert_variable(self.parameters[int(self.tree.selection()[0])].name)

    def move(self, step):
        if not self.tree.selection():
            return
        i = int(self.tree.selection()[0])
        if not 0 <= i + step < len(self.parameters):
            return
        item = self.parameters.pop(i)
        if step:
            self.parameters.insert(i + step, item)
        self.draw(i + step)

    def edit(self, new=False):
        if not new and not self.tree.selection():
            return
        i = len(self.parameters) if new else int(self.tree.selection()[0])
        p = QuickParameter("", "") if new else self.parameters[i]
        window = modal(self, tr("Inmatningsfält"), (460, 430))
        page = ttk.Frame(window, padding=px(18))
        page.pack(fill="both", expand=True)
        label, name, options = [tk.StringVar(value=v) for v in (p.label, p.name, ", ".join(p.choices))]
        required = tk.BooleanVar(value=p.required)
        first = ttk.Entry(page, textvariable=label)
        variable = ttk.Entry(page, textvariable=name)
        kind = MenuCombobox(page, values=self.types, state="readonly")
        kind.current(FIELD_TYPES.index(p.kind))
        choices = ttk.Entry(page, textvariable=options)
        for caption, widget in [(tr("Etikett"), first), (tr("Variabel"), variable),
                                (tr("Typ"), kind), (tr("Alternativ, separerade med komma"), choices)]:
            ttk.Label(page, text=caption, style="Field.TLabel").pack(anchor="w", pady=(px(6), px(3)))
            widget.pack(fill="x")

        def update(_=None):
            choices.configure(state="normal" if FIELD_TYPES[kind.current()] in ("dropdown", "multi") else "disabled")
        kind.bind("<<ComboboxSelected>>", update)
        update()
        ttk.Checkbutton(page, text=tr("Obligatoriskt"), variable=required).pack(anchor="w", pady=px(10))
        error = ttk.Label(page, wraplength=px(400))
        error.pack(anchor="w")

        def save():
            key = FIELD_TYPES[kind.current()]
            values = tuple(s.strip() for s in options.get().split(",")) if key in ("dropdown", "multi") else ()
            field = QuickParameter(name.get().strip(), label.get().strip() or name.get().strip(), key, values, required.get())
            fields = self.parameters.copy()
            fields[i:i + 1] = [field]
            try:
                if parse_parameters(format_parameters(fields)) != tuple(fields):
                    raise ValueError(tr("Kontrollera variabelnamn och alternativ."))
            except ValueError as exc:
                error.configure(text=str(exc))
                return
            self.parameters = fields
            self.draw(i)
            window.destroy()
        footer = ttk.Frame(page)
        footer.pack(side="bottom", fill="x")
        ttk.Button(footer, text=tr("Spara"), command=save, style="Primary.TButton").pack(side="right")
        ttk.Button(footer, text=tr("Avbryt"), command=window.destroy).pack(side="right", padx=px(6))
        first.focus_set()

    def preview(self):
        fields = self.values()
        window = modal(self, tr("Förhandsgranska"), (525, 460))
        body = scroll_area(window)
        body.columnconfigure(0, weight=1)
        body.variables = []
        if not fields:
            ttk.Label(body, text=tr("Inga fält"), style="PageField.TLabel").grid(padx=px(18), pady=px(18))
        for i, p in enumerate(fields):
            ttk.Label(body, text=p.label, style="PageField.TLabel").grid(row=2*i, column=0, sticky="w", pady=px(5))
            field = tk.StringVar()
            body.variables.append(field)
            input_field(body, 2*i+1, p, field)
