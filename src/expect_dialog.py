"""Dialog for a cell's output rules (when its result counts as a deviation)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from i18n import tr
import dialogs
from expectations import compile_pattern
from theme import MONO, SELECTED, SELECT_TEXT, SURFACE, TEXT, WELL, center_window, native_window, px


class ExpectDialog:
    def __init__(self, parent, title, subtitle, fail, require, on_save, *, sample=""):
        self.on_save = on_save
        window = self.window = tk.Toplevel(parent, background=SURFACE)
        native_window(window)
        window.title(title)
        window.transient(parent)
        center_window(window, parent, (px(560), px(520)))
        window.minsize(px(420), px(420))
        window.grab_set()
        page = ttk.Frame(window, padding=px(18))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)
        page.rowconfigure(6, weight=1)
        ttk.Label(page, text=title, style="DialogTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            page, style="Hint.TLabel", wraplength=px(510), justify="left",
            text=tr("{0}\nEn rad per mönster. Vanlig text söks som den är. Skriv /uttryck/ för ett reguljärt uttryck, till exempel /Last_Errno: [1-9]/. Cellen räknas som Avvikelse även när slutkoden är 0.", subtitle),
        ).grid(row=1, column=0, sticky="ew", pady=(px(2), px(12)))
        ttk.Label(page, text=tr("Fel om utskriften innehåller"), style="Field.TLabel").grid(row=2, column=0, sticky="w")
        self.fail = self.text_box(page, 3, fail)
        ttk.Label(page, text=tr("Fel om utskriften saknar"), style="Field.TLabel").grid(
            row=5, column=0, sticky="w", pady=(px(12), 0),
        )
        self.require = self.text_box(page, 6, require)
        self.sample = sample
        self.result = ttk.Label(page, style="Hint.TLabel", wraplength=px(510), justify="left")
        self.result.grid(row=7, column=0, sticky="ew", pady=(px(8), 0))
        footer = ttk.Frame(page)
        footer.grid(row=8, column=0, sticky="ew", pady=(px(12), 0))
        if sample:
            ttk.Button(footer, text=tr("Testa mot senaste utskrift"), command=self.try_sample).pack(side="left")
        ttk.Button(footer, text=tr("Spara"), style="Primary.TButton", command=self.save).pack(side="right")
        ttk.Button(footer, text=tr("Avbryt"), command=window.destroy).pack(side="right", padx=(0, px(6)))
        ttk.Button(footer, text=tr("Rensa"), command=self.clear).pack(side="right", padx=(0, px(6)))
        window.bind("<Escape>", lambda _event: window.destroy())
        self.fail.focus_set()

    def text_box(self, page, row, lines):
        well = ttk.Frame(page, style="DialogWell.TFrame", padding=px(3))
        well.grid(row=row, column=0, sticky="nsew", pady=(px(4), 0))
        box = tk.Text(
            well, height=4, width=1, wrap="none", font=MONO, background=WELL, foreground=TEXT, insertbackground=TEXT,
            selectbackground=SELECTED, selectforeground=SELECT_TEXT, borderwidth=0, highlightthickness=0,
            padx=px(8), pady=px(6), undo=True,
        )
        box.pack(fill="both", expand=True)
        box.insert("1.0", "\n".join(lines))
        return box

    def patterns(self, box):
        return [line.strip() for line in box.get("1.0", "end").splitlines() if line.strip()]

    def validate(self):
        fail, require = self.patterns(self.fail), self.patterns(self.require)
        for pattern in (*fail, *require):
            compile_pattern(pattern)
        return fail, require

    def try_sample(self):
        from expectations import evaluate

        try:
            fail, require = self.validate()
        except ValueError as error:
            self.result.configure(text=str(error))
            return
        problems = evaluate(self.sample, fail, require)
        self.result.configure(
            text=tr("Senaste utskriften: ") + ("; ".join(problems) if problems else tr("inga avvikelser."))
        )

    def clear(self):
        for box in (self.fail, self.require):
            box.delete("1.0", "end")

    def save(self):
        try:
            fail, require = self.validate()
        except ValueError as error:
            dialogs.showerror(tr("Ogiltigt mönster"), str(error), parent=self.window)
            return
        self.on_save(fail, require)
        self.window.destroy()
