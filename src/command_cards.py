from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont, ttk

from i18n import tr
from icons import icon_set
from theme import (
    ACCENT, ACCENT_TEXT, BACKGROUND, CAPTION, CODE_COMMAND, CODE_COMMENT, CODE_KEYWORD, CODE_NUMBER, CODE_OPERATOR,
    CODE_STRING, CODE_TEXT, CODE_VARIABLE, DIM, EDGE, ERROR, ERROR_TEXT, ERROR_TINT, FAINT, MONO, MUTED, SECONDARY,
    SELECTED, SELECT_TEXT, SEMIBOLD, SMALL_FONT, SMALL_MONO, SMALL_SEMIBOLD, SUCCESS, SURFACE, TEXT,
    WARNING, WELL, px,
)
from ui_actions import Tooltip, context_menu, fit_text, popup_menu

ROW_HOVER = "#121820"
MAX_CODE_LINES = 12

SHELL_KEYWORDS = (
    "if then else elif fi for while until do done case esac in function return exit local export select "
    "break continue time declare readonly unset source"
).split()
PYTHON_KEYWORDS = (
    "and as assert async await break class continue def del elif else except finally for from global if import "
    "in is lambda nonlocal not or pass raise return try while with yield None True False"
).split()
# Syntax colours by highlight tag, for every read-only script view.
CODE_COLORS = (
    ("comment", CODE_COMMENT), ("string", CODE_STRING), ("variable", CODE_VARIABLE),
    ("keyword", CODE_KEYWORD), ("number", CODE_NUMBER), ("operator", CODE_OPERATOR),
    ("command", CODE_COMMAND),
)
COMMAND_STARTERS = {"then", "do", "else", "elif", "if", "while", "until", "time", "!", "{", "("}


def cell_title(check, position=None):
    """(title, first command). ``position`` numbers an untitled cell among the workbook's runnable cells."""
    lines = [line.strip() for line in check.source.splitlines() if line.strip()]
    has_title = bool(lines and lines[0].startswith("# "))
    title = lines[0][2:] if has_title else tr("Cell {0}", position or check.number)
    command = next(iter(lines[1:] if has_title else lines), "")
    return title, command


def cell_type(check):
    """Compact type label, its tooltip and whether it is a warning."""
    if check.unsupported:
        return tr("Ej stödd"), check.unsupported, True
    if check.interpreter:
        return check.interpreter, tr("Körs via SSH med interpreter: {0}", check.interpreter), False
    return "Shell", tr("Shell-kommando som körs via SSH"), False


def highlight(text, source, language):
    """Apply restrained syntax colouring; the text content is not changed."""
    for tag in ("comment", "string", "variable", "keyword", "number", "operator", "command"):
        text.tag_remove(tag, "1.0", "end")
    python = language == "python"
    keywords = PYTHON_KEYWORDS if python else SHELL_KEYWORDS
    pattern = re.compile(
        r'(?P<string>"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')'
        r"|(?P<comment>(?:(?<=\s)|(?<=^)|(?<=;))#[^\n]*)"
        r"|(?P<variable>\$\{[^}\n]*\}|\$[A-Za-z_][A-Za-z0-9_]*|\$[0-9@#?$!*-])"
        r"|(?P<operator>\|\||&&|;;|\$\(|[|;&<>()]+)"
        r"|(?P<number>\b\d+(?:\.\d+)?\b)"
        r"|(?P<word>[A-Za-z_./~][\w./+:@~-]*)"
        r"|(?P<newline>\n)",
        re.M,
    )
    command_position = True
    for match in pattern.finditer(source):
        kind = match.lastgroup
        start, end = match.span()
        tag = None
        if kind == "newline":
            command_position = True
            continue
        if kind == "word":
            word = match.group()
            if word in keywords:
                tag = "keyword"
                command_position = word in COMMAND_STARTERS or not python and word in ("then", "do", "else")
            elif command_position and not python and "=" not in source[end:end + 1]:
                tag = "command"
                command_position = False
            else:
                command_position = False
        elif kind == "operator":
            tag = "operator"
            command_position = not python and any(char in match.group() for char in "|;&(")
        else:
            tag = kind
            if kind != "comment":
                command_position = False
        if tag:
            text.tag_add(tag, f"1.0 + {start} chars", f"1.0 + {end} chars")


def language_of(check):
    interpreter = check.interpreter.split()[0].casefold() if check.interpreter else ""
    if interpreter.startswith("python"):
        return "python"
    if interpreter:
        return "other"
    return "shell"


class CommandCards(ttk.Frame):
    """Scrollable list of workbook cells; the selected cell expands with its preview and latest results."""

    def __init__(self, parent, run, populate_menu, show_results, on_select):
        super().__init__(parent, style="Page.TFrame")
        self.on_select = on_select
        self.populate_menu = populate_menu
        self.icons = icon_set(self)
        self.cards = {}
        self.rows = {}
        # Set by the app: cell number -> (source, label, tooltip, count, changed), and the assign callback.
        self.assignment_info = {}
        self.on_assign = None
        # Cell number in the file -> its place among the runnable cells (1, 2, 3 …), as shown on the cards.
        self.positions = {}
        # Cell number -> (fail patterns, required patterns, changed), and the edit callback.
        self.rule_info = {}
        self.on_rules = None
        self.selected = None
        self.hovered = None
        self.canvas = tk.Canvas(self, background=BACKGROUND, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview, style="Page.Vertical.TScrollbar",
        )
        self.canvas.configure(yscrollcommand=self.update_scrollbar)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.stack = tk.Frame(self.canvas, background=BACKGROUND)
        self.window = self.canvas.create_window(0, 0, window=self.stack, anchor="nw")
        window = self.window
        self.stack_width = None
        self.width_job = None
        self.canvas.bind("<Configure>", self.canvas_resized)
        self.stack.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox(window)))
        # Every widget in a card gets this tag so scrolling works over its labels and buttons.
        self.wheel_tag = f"CommandWheel{self}"
        self.bind_class(self.wheel_tag, "<MouseWheel>", self.scroll)
        self.track_wheel(self.canvas)
        self.track_wheel(self.stack)
        self.empty = ttk.Label(self.stack, style="Empty.TLabel", wraplength=px(420))
        self.title_font = tkfont.nametofont(SEMIBOLD)
        self.snippet_font = tkfont.nametofont(SMALL_MONO)
        self.chevrons = {
            False: self.icons.get("chevron_right", DIM, size=px(14)),
            True: self.icons.get("chevron_down", MUTED, size=px(14)),
        }

        # One accent bar, moved to the expanded cell.
        self.accent = tk.Frame(self.stack, background=ACCENT, width=px(2))
        self.track_wheel(self.accent)
        # Actions shown on the expanded cell.
        self.run_button = ttk.Button(
            self.stack, text=tr("Kör vald cell"), command=run, style="Cell.TButton", compound="left",
            image=(self.icons.get("play", ACCENT_TEXT, size=px(14)), "disabled", self.icons.get("play", FAINT, size=px(14))),
        )
        Tooltip(self.run_button, tr("Kör den här cellen mot valda servrar."))
        self.menu_button = ttk.Button(
            self.stack, text=tr("Fler cellåtgärder"), image=self.icons.get("more", MUTED), compound="image",
            style="CardGhost.TButton", command=self.open_selected_menu,
        )
        Tooltip(self.menu_button, tr("Fler cellåtgärder"))

        # Expanded cell body: metadata, read-only script preview and inline results.
        self.details = tk.Frame(self.stack, background=SURFACE)
        self.meta = tk.Frame(self.details, background=SURFACE)
        # The links sit right after their values; the last column takes the spare width.
        self.meta.columnconfigure(3, weight=1)
        code = self.code = tk.Frame(self.details, background=WELL)
        code.pack(fill="x", padx=(px(36), px(14)), pady=(0, px(12)))
        code_bar = tk.Frame(code, background=WELL)
        code_bar.pack(fill="x", padx=(px(12), px(8)), pady=(px(6), 0))
        self.code_label = tk.Label(
            code_bar, text=tr("FÖRHANDSVISNING"), font=CAPTION, foreground=FAINT, background=WELL, anchor="w",
        )
        self.code_label.pack(side="left")
        Tooltip(self.code_label, tr("Skrivskyddad förhandsvisning av skriptet. Ändra cellen med Redigera cell… i cellmenyn."))
        self.source = tk.Text(
            code, height=1, width=1, wrap="word", font=MONO, state="disabled", background=WELL,
            foreground=CODE_TEXT, borderwidth=0, highlightthickness=0, padx=px(12), pady=px(6),
            exportselection=False, selectbackground=SELECTED, selectforeground=SELECT_TEXT,
            inactiveselectbackground=SELECTED, spacing1=px(1), spacing3=px(1), cursor="xterm",
        )
        for tag, color in CODE_COLORS:
            self.source.tag_configure(tag, foreground=color)
        self.source.tag_raise("sel")
        self.code_scrollbar = ttk.Scrollbar(code, orient="vertical", command=self.source.yview)
        self.source.configure(yscrollcommand=self.update_code_scrollbar)
        self.source.pack(side="left", fill="both", expand=True, pady=(0, px(4)))

        self.inline = tk.Frame(self.details, background=SURFACE)
        heading = tk.Frame(self.inline, background=SURFACE)
        heading.pack(fill="x", pady=(0, px(6)))
        tk.Label(
            heading, text=tr("RESULTAT PER SERVER"), font=CAPTION, foreground=DIM, background=SURFACE,
        ).pack(side="left")
        self.summary = tk.Label(heading, font=SMALL_SEMIBOLD, foreground=MUTED, background=SURFACE)
        self.summary.pack(side="left", padx=(px(10), 0))
        show = ttk.Button(
            heading, text=tr("Visa resultat"), command=show_results, style="CardGhost.TButton",
            image=self.icons.get("external", MUTED, size=px(14)), compound="left",
        )
        show.pack(side="right")
        Tooltip(show, tr("Öppna fliken Resultat med full kommandoutskrift."))
        self.result_rows = tk.Frame(self.inline, background=SURFACE)
        self.result_rows.pack(fill="x")
        for widget in (self.details, self.meta, code, code_bar, self.code_label, self.inline,
                       heading, self.summary, self.result_rows, self.run_button, self.menu_button, show):
            self.track_wheel(widget)
        self.menu = context_menu(self.stack)

    def canvas_resized(self, event):
        # Re-flowing every cell is the costly part of a window resize, so while the user
        # drags the window edge the cells keep their width and re-flow once it pauses.
        self.pending_width = event.width
        if self.stack_width is None:
            self.apply_width()
            return
        if self.width_job is not None:
            self.after_cancel(self.width_job)
        self.width_job = self.after(120, self.apply_width)

    def apply_width(self):
        self.width_job = None
        if self.pending_width != self.stack_width:
            self.stack_width = self.pending_width
            self.canvas.itemconfigure(self.window, width=self.pending_width)

    # --- Scrolling -----------------------------------------------------------
    def update_scrollbar(self, first, last):
        self.scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            if self.scrollbar.winfo_manager():
                self.scrollbar.pack_forget()
        elif not self.scrollbar.winfo_manager():
            self.scrollbar.pack(side="right", fill="y", before=self.canvas, padx=(px(4), 0))

    def update_code_scrollbar(self, first, last):
        self.code_scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            if self.code_scrollbar.winfo_manager():
                self.code_scrollbar.pack_forget()
        elif not self.code_scrollbar.winfo_manager():
            self.code_scrollbar.pack(side="right", fill="y", padx=(0, px(3)), pady=(0, px(4)), before=self.source)

    def track_wheel(self, widget):
        tags = widget.bindtags()
        if self.wheel_tag not in tags:
            widget.bindtags((tags[0], self.wheel_tag, *tags[1:]))

    def scroll(self, event):
        if event.widget is self.source and self.code_scrollbar.winfo_manager():
            return None
        self.canvas.yview_scroll(-max(1, abs(event.delta) // 120) if event.delta > 0 else
                                 max(1, abs(event.delta) // 120), "units")
        return "break"

    # --- Cells ---------------------------------------------------------------
    def set_commands(self, checks, *, selected=None, empty="Arbetsboken har inga körbara celler."):
        self.run_button.grid_forget()
        self.menu_button.grid_forget()
        self.details.grid_forget()
        self.accent.place_forget()
        for card, _ in self.cards.values():
            card.destroy()
        self.cards.clear()
        self.rows.clear()
        self.selected = None
        self.hovered = None
        self.empty.pack_forget()
        self.canvas.yview_moveto(0)
        for check in checks:
            self.build_card(check)
        if self.cards:
            self.select(selected if selected in self.cards else next(iter(self.cards)))
        else:
            self.empty.configure(text=empty)
            self.empty.pack(anchor="w", padx=px(12), pady=px(20))
            self.on_select(None)

    def build_card(self, check):
        # Each Tk widget is a native window on Windows and every one is redrawn when the
        # window is resized, so a row is kept to five widgets laid out on one grid.
        position = self.positions.get(check.number, check.number)
        title, command = cell_title(check, position)
        kind, kind_tip, warning = cell_type(check)
        card = tk.Frame(
            self.stack, background=BACKGROUND, highlightthickness=1, highlightbackground=BACKGROUND,
            highlightcolor=BACKGROUND,
        )
        card.pack(fill="x", pady=(0, 1))
        card.columnconfigure(2, weight=1)
        card.rowconfigure(0, minsize=px(38))
        lead = tk.Label(
            card, image=self.chevrons[False], text=f"{position:>2}", compound="left", font=SMALL_MONO,
            foreground=DIM, background=BACKGROUND, padx=0,
        )
        lead.grid(row=0, column=0, sticky="w", padx=(px(9), px(12)))
        name = tk.Label(
            card, text=title, font=SEMIBOLD, foreground=TEXT, background=BACKGROUND, anchor="w", takefocus=1,
            highlightthickness=0,
        )
        name.grid(row=0, column=1, sticky="w")
        snippet = tk.Label(
            card, text=command, font=SMALL_MONO, foreground=DIM, background=BACKGROUND, anchor="w", width=1,
        )
        snippet.grid(row=0, column=2, sticky="ew", padx=(px(12), 0))
        badge = tk.Label(
            card, text=kind, font=SMALL_MONO if check.interpreter and not warning else SMALL_FONT,
            foreground=WARNING if warning else DIM, background=BACKGROUND,
            image=self.icons.get("warning", WARNING, size=px(13)) if warning else "", compound="left",
            padx=px(4),
        )
        badge.grid(row=0, column=6, sticky="e", padx=(px(8), px(10)))
        Tooltip(badge, kind_tip)
        row = {
            "card": card, "lead": lead, "name": name, "badge": badge, "snippet": snippet, "title": title,
            "command": command,
        }
        source, label, tip, _count, changed = self.assignment_info.get(check.number, (None, "", "", 0, False))
        if source == "cell":
            # Cells with their own servers show them; cells that follow the workbook stay quiet.
            assigned = tk.Label(
                card, text=fit_text(SMALL_FONT, label, px(170)), font=SMALL_FONT,
                foreground=WARNING if changed else SECONDARY, background=BACKGROUND, compound="left", padx=px(4),
                image=self.icons.get("warning" if changed else "server", WARNING if changed else ACCENT_TEXT, size=px(13)),
            )
            assigned.grid(row=0, column=5, sticky="e", padx=(px(8), 0))
            Tooltip(assigned, (tr("Cellen har ändrats sedan servrarna tilldelades.\n") if changed else tr("Cellens servrar:\n")) + tip)
            row["assign"] = assigned
        self.rows[check] = row
        Tooltip(name, lambda: title if name.cget("text") != title else None)
        Tooltip(snippet, lambda: command if snippet.cget("text") != command else None)
        card.bind("<Configure>", lambda _event, check=check: self.fit_header(check))
        for widget in (card, lead, name, badge, snippet, *([row["assign"]] if "assign" in row else [])):
            self.track_wheel(widget)
            widget.bind("<Button-3>", lambda event, check=check: self.open_menu(event, check))
            widget.bind("<Button-1>", lambda _event, check=check: self.click(check))
            widget.bind("<Enter>", lambda _event, check=check: self.hover(check), add="+")
            widget.bind("<Leave>", lambda _event, check=check: self.after_idle(self.check_hover), add="+")
        for sequence in ("<Shift-F10>", "<Menu>"):
            name.bind(sequence, lambda event, check=check: self.open_menu(event, check))
        for sequence in ("<Return>", "<space>"):
            name.bind(sequence, lambda _event, check=check: self.select(check) or "break")
        name.bind("<Up>", lambda event, check=check: self.move(check, -1))
        name.bind("<Down>", lambda event, check=check: self.move(check, 1))
        name.bind("<FocusIn>", lambda _event, check=check: self.focus_ring(check, True))
        name.bind("<FocusOut>", lambda _event, check=check: self.focus_ring(check, False))
        self.cards[check] = card, name

    def fit_header(self, check):
        row = self.rows.get(check)
        if row is None:
            return
        width = row["card"].winfo_width()
        if width <= 1:
            return
        expanded = check == self.selected
        fixed = row["lead"].winfo_reqwidth() + px(36) + row["badge"].winfo_reqwidth() + px(18)
        if "assign" in row:
            fixed += row["assign"].winfo_reqwidth() + px(8)
        if expanded:
            fixed += self.run_button.winfo_reqwidth() + self.menu_button.winfo_reqwidth() + px(12)
        available = max(0, width - fixed)
        if (available, expanded) == row.get("fitted"):
            return
        row["fitted"] = (available, expanded)
        title, command = row["title"], row["command"]
        title_width = self.title_font.measure(title)
        if expanded or not command:
            limit = available
        else:
            # Titles are more important than command previews: the preview shrinks first.
            limit = max(int(available * 0.68), available - self.snippet_font.measure(command) - px(12))
        shown = fit_text(self.title_font, title, min(title_width, limit))
        if row["name"].cget("text") != shown:
            row["name"].configure(text=shown)
        if not expanded:
            remaining = available - self.title_font.measure(shown) - px(12)
            snippet = fit_text(self.snippet_font, command, remaining) if remaining > px(24) else ""
            if row["snippet"].cget("text") != snippet:
                row["snippet"].configure(text=snippet)

    def paint(self, check):
        row = self.rows[check]
        expanded = check == self.selected
        hovered = check == self.hovered and not expanded
        background = SURFACE if expanded else (ROW_HOVER if hovered else BACKGROUND)
        for key in ("card", "lead", "name", "badge", "snippet", "assign"):
            if key in row:
                row[key].configure(background=background)
        row["card"].configure(
            highlightbackground=EDGE if expanded else background,
            highlightcolor=EDGE if expanded else background,
        )
        row["lead"].configure(image=self.chevrons[expanded], foreground=SECONDARY if expanded else DIM)

    def focus_ring(self, check, focused):
        row = self.rows.get(check)
        if row is None:
            return
        if focused:
            row["card"].configure(highlightbackground=ACCENT, highlightcolor=ACCENT)
            row["name"].configure(foreground=ACCENT_TEXT)
        else:
            row["name"].configure(foreground=TEXT)
            self.paint(check)

    def hover(self, check):
        if self.hovered != check:
            previous, self.hovered = self.hovered, check
            if previous in self.rows:
                self.paint(previous)
            self.paint(check)

    def check_hover(self):
        if self.hovered not in self.rows:
            return
        card = self.rows[self.hovered]["card"]
        try:
            widget = self.winfo_containing(*self.winfo_pointerxy())
        except (KeyError, tk.TclError):
            widget = None
        while widget is not None and widget is not card:
            widget = widget.master
        if widget is None:
            previous, self.hovered = self.hovered, None
            self.paint(previous)

    def click(self, check):
        self.select(check)
        self.cards[check][1].focus_set()

    def select(self, check):
        if self.selected in self.cards and self.selected != check:
            old = self.selected
            self.run_button.grid_forget()
            self.menu_button.grid_forget()
            self.details.grid_forget()
            self.rows[old]["snippet"].grid()
            self.selected = None
            self.paint(old)
            self.fit_header(old)
        row = self.rows[check]
        self.selected = check
        row["snippet"].grid_remove()
        self.run_button.grid(in_=row["card"], row=0, column=3, sticky="e", padx=(px(8), px(4)))
        self.menu_button.grid(in_=row["card"], row=0, column=4, sticky="e", padx=(0, px(2)))
        self.run_button.lift()
        self.menu_button.lift()
        self.details.grid(in_=row["card"], row=1, column=0, columnspan=7, sticky="ew")
        self.details.lift()
        self.accent.place(in_=row["card"], x=0, y=0, relheight=1)
        self.accent.lift()
        self.paint(check)
        self.fit_header(check)
        self.on_select(check)

    def move(self, check, step):
        keys = list(self.cards)
        position = min(max(keys.index(check) + step, 0), len(keys) - 1)
        selected = keys[position]
        self.select(selected)
        card, name = self.cards[selected]
        name.focus_set()
        self.update_idletasks()
        if card.winfo_y() + card.winfo_height() > self.canvas.canvasy(self.canvas.winfo_height()):
            self.canvas.yview_moveto((card.winfo_y() + card.winfo_height() - self.canvas.winfo_height()) /
                                    self.stack.winfo_height())
        elif card.winfo_y() < self.canvas.canvasy(0):
            self.canvas.yview_moveto(card.winfo_y() / self.stack.winfo_height())
        return "break"

    def open_menu(self, event, check):
        self.select(check)
        self.cards[check][1].focus_set()
        self.menu.clear()
        self.populate_menu(self.menu, check.number)
        if event is not None and event.num == 3:
            return popup_menu(self.menu, event.x_root, event.y_root)
        widget = event.widget if event is not None else self.menu_button
        return popup_menu(self.menu, widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def open_selected_menu(self):
        if self.selected in self.cards:
            self.menu.clear()
            self.populate_menu(self.menu, self.selected.number)
            button = self.menu_button
            popup_menu(self.menu, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    # --- Expanded content ----------------------------------------------------
    def show_preview(self, check):
        for widget in self.meta.winfo_children():
            widget.destroy()
        self.meta.pack_forget()
        self.source.configure(state="normal")
        self.source.delete("1.0", "end")
        if check is None:
            self.source.configure(state="disabled")
            return
        source, label, tip, count, changed = self.assignment_info.get(check.number, (None, "", "", 0, False))
        if source == "cell":
            servers = label + ("" if count == 1 else tr("  ·  {0} servrar", count))
        elif source == "book":
            servers = tr("Från arbetsboken: {0}", label)
        else:
            servers = tr("Valda servrar i sidopanelen")
        key = tk.Label(self.meta, text=tr("SERVRAR"), font=CAPTION, foreground=DIM, background=SURFACE, anchor="w")
        key.grid(row=0, column=0, sticky="w", padx=(0, px(12)))
        value = tk.Label(
            self.meta, text=servers, font=SMALL_FONT, foreground=SECONDARY if source else DIM, background=SURFACE,
            anchor="w", image=self.icons.get("server", ACCENT_TEXT if source == "cell" else DIM, size=px(13)),
            compound="left", padx=0,
        )
        value.grid(row=0, column=1, sticky="w")
        if tip:
            Tooltip(value, tip)
        change = ttk.Button(
            self.meta, text=tr("Ändra servrar…"), style="CardGhost.TButton",
            command=lambda number=check.number: self.on_assign and self.on_assign(number),
        )
        change.grid(row=0, column=2, sticky="w", padx=(px(10), 0))
        Tooltip(change, tr("Välj vilka servrar den här cellen körs mot."))
        for widget in (key, value, change):
            self.track_wheel(widget)
        fail, require, rules_changed = self.rule_info.get(check.number, ((), (), False))
        if fail or require:
            parts = []
            if fail:
                parts.append(tr("fel om {0}{1}", ', '.join(fail[:2]), ' …' if len(fail) > 2 else ''))
            if require:
                parts.append(tr("kräver {0}{1}", ', '.join(require[:2]), ' …' if len(require) > 2 else ''))
            rule_text = tr("Slutkod 0 och ") + "; ".join(parts)
        else:
            rule_text = tr("Endast slutkod 0")
        rule_key = tk.Label(self.meta, text=tr("KONTROLL"), font=CAPTION, foreground=DIM, background=SURFACE, anchor="w")
        rule_key.grid(row=1, column=0, sticky="w", padx=(0, px(12)))
        rule_value = tk.Label(
            self.meta, text=fit_text(SMALL_FONT, rule_text, px(620)), font=SMALL_FONT,
            foreground=WARNING if rules_changed else (SECONDARY if fail or require else DIM), background=SURFACE,
            anchor="w", image=self.icons.get("check", ACCENT_TEXT if fail or require else DIM, size=px(13)),
            compound="left", padx=0,
        )
        rule_value.grid(row=1, column=1, sticky="w")
        Tooltip(rule_value, "\n".join(
            [tr("Fel om utskriften innehåller: {0}", p) for p in fail] + [tr("Fel om utskriften saknar: {0}", p) for p in require]
        ) or tr("Cellen är godkänd när skriptet slutar med slutkod 0."))
        rule_button = ttk.Button(
            self.meta, text=tr("Ändra kontroll…"), style="CardGhost.TButton",
            command=lambda number=check.number: self.on_rules and self.on_rules(number),
        )
        rule_button.grid(row=1, column=2, sticky="w", padx=(px(10), 0))
        Tooltip(rule_button, tr("Ange när cellens utskrift ska räknas som en avvikelse."))
        for widget in (rule_key, rule_value, rule_button):
            self.track_wheel(widget)
        offset = 2
        if changed:
            stale = tk.Label(
                self.meta, text=tr("Cellen har ändrats sedan servrarna tilldelades. Kontrollera tilldelningen."),
                font=SMALL_FONT, foreground=WARNING, background=SURFACE, anchor="w", compound="left",
                image=self.icons.get("warning", WARNING, size=px(13)), padx=0,
            )
            stale.grid(row=2, column=1, columnspan=3, sticky="w", pady=(0, px(2)))
            offset = 3
        rows = []
        if check.selectors:
            rows.append((tr("VÄRDREGEL"), " @ ".join(check.selectors), tr("Servrar som cellen körs mot. Regeln läses från raden #@.")))
        if check.interpreter:
            rows.append(("INTERPRETER", check.interpreter, tr("Kommandot som kör cellens skript på servern.")))
        for index, (label, value, tip) in enumerate(rows):
            key = tk.Label(self.meta, text=label, font=CAPTION, foreground=DIM, background=SURFACE, anchor="nw")
            key.grid(row=index + offset, column=0, sticky="nw", padx=(0, px(12)), pady=(px(3), px(3)))
            Tooltip(key, tip)
            field = tk.Text(
                self.meta, height=1, width=1, wrap="char", font=SMALL_MONO, foreground=SECONDARY, background=SURFACE,
                borderwidth=0, highlightthickness=0, padx=0, pady=px(2), selectbackground=SELECTED,
                selectforeground=SELECT_TEXT, inactiveselectbackground=SELECTED, cursor="xterm",
            )
            field.insert("1.0", value)
            field.configure(state="disabled")
            field.grid(row=index + offset, column=1, columnspan=3, sticky="ew", pady=(px(1), px(1)))
            field.bind("<Configure>", lambda _event, field=field: self.fit_field(field))
            self.track_wheel(key)
            self.track_wheel(field)
        if check.unsupported:
            note = tk.Label(
                self.meta, text=check.unsupported, font=SMALL_FONT, foreground=WARNING, background=SURFACE,
                image=self.icons.get("warning", WARNING, size=px(14)), compound="left", padx=0, anchor="w",
                justify="left", wraplength=px(560),
            )
            note.grid(row=len(rows) + offset, column=0, columnspan=4, sticky="w", pady=(px(4), px(2)))
            self.track_wheel(note)
        self.meta.pack(fill="x", padx=(px(36), px(14)), pady=(0, px(10)), before=self.code)
        self.source.insert("1.0", check.source)
        highlight(self.source, check.source, language_of(check))
        lines = max(1, len(check.source.splitlines()))
        self.source.configure(height=min(MAX_CODE_LINES, lines), state="disabled")

    def fit_field(self, field):
        try:
            lines = field.count("1.0", "end", "displaylines")[0]
        except (TypeError, tk.TclError):
            return
        if lines and int(field.cget("height")) != lines:
            field.configure(height=lines)

    def show_results(self, runs):
        for widget in self.result_rows.winfo_children():
            widget.destroy()
        if not runs:
            self.inline.pack_forget()
            return
        if not self.inline.winfo_manager():
            self.inline.pack(fill="x", padx=(px(36), px(14)), pady=(0, px(12)))
        self.summary.configure(text=tr("{0}/{1} godkända", sum(item.ok for item in runs), len(runs)))
        self.result_rows.columnconfigure(3, weight=1)
        for item in runs[-4:]:
            deviation = item.status == tr("Avvikelse")
            background = SURFACE if item.ok else ("#2a2412" if deviation else ERROR_TINT)
            row = tk.Frame(self.result_rows, background=background)
            row.pack(fill="x", pady=(0, 1))
            row.columnconfigure(4, weight=1)
            icon = tk.Label(
                row, image=self.icons.get(
                    "check" if item.ok else "warning" if deviation else "cross",
                    SUCCESS if item.ok else WARNING if deviation else ERROR, size=px(14),
                ),
                background=background,
            )
            icon.grid(row=0, column=0, padx=(px(8), px(8)), pady=px(5))
            host_name = item.host_id.rsplit("/", 1)[-1]
            host = tk.Label(
                row, text=fit_text(SMALL_SEMIBOLD, host_name, px(190)), font=SMALL_SEMIBOLD,
                foreground=TEXT if item.ok else WARNING if deviation else ERROR_TEXT, background=background, anchor="w",
            )
            host.grid(row=0, column=1, sticky="w", padx=(0, px(10)))
            Tooltip(host, item.host_id)
            address = tk.Label(row, text=item.address, font=SMALL_MONO, foreground=DIM, background=background, anchor="w")
            address.grid(row=0, column=2, sticky="w", padx=(0, px(10)))
            status = tk.Label(
                row, text=item.status, font=SMALL_FONT,
                foreground=MUTED if item.ok else WARNING if deviation else ERROR_TEXT,
                background=background, anchor="w",
            )
            status.grid(row=0, column=3, sticky="w", padx=(0, px(10)))
            message = tk.Label(
                row, text=item.preview, font=SMALL_MONO, foreground=SECONDARY, background=background, anchor="w",
                width=1,
            )
            message.grid(row=0, column=4, sticky="ew", padx=(0, px(10)))
            Tooltip(message, item.preview)
            duration = tk.Label(
                row, text=f"{item.elapsed_ms} ms", font=SMALL_MONO, foreground=DIM, background=background, anchor="e",
            )
            duration.grid(row=0, column=5, sticky="e", padx=(0, px(10)))
            for widget in (row, icon, host, address, status, message, duration):
                self.track_wheel(widget)
