from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont, ttk

from i18n import tr
import dialogs
from context_menu import ContextMenu
from theme import EDGE, ELEVATED, SECONDARY, SMALL_FONT, SURFACE, center_window, native_window, px


def ask_secret(parent, title, heading, message, *, label="Lösenord"):
    """Themed modal prompt for a password, passphrase or one-time code. Returns None on cancel."""
    owner = parent.winfo_toplevel()
    dialog = tk.Toplevel(owner, background=SURFACE)
    native_window(dialog)
    dialog.withdraw()
    dialog.title(title)
    dialog.transient(owner)
    dialog.resizable(False, False)
    result = []
    form = ttk.Frame(dialog, padding=px(20))
    form.pack(fill="both", expand=True)
    form.columnconfigure(0, weight=1)
    ttk.Label(form, text=heading, style="DialogTitle.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(form, text=message, style="Hint.TLabel", wraplength=px(380), justify="left").grid(
        row=1, column=0, sticky="w", pady=(px(4), px(14)),
    )
    ttk.Label(form, text=tr(label), style="Field.TLabel").grid(row=2, column=0, sticky="w", pady=(0, px(4)))
    entry = ttk.Entry(form, show="•", width=40)
    entry.grid(row=3, column=0, sticky="ew")
    buttons = ttk.Frame(form)
    buttons.grid(row=4, column=0, sticky="e", pady=(px(16), 0))

    def accept(_event=None):
        result.append(entry.get())
        entry.delete(0, "end")
        dialog.destroy()

    def cancel(_event=None):
        entry.delete(0, "end")
        dialog.destroy()

    ttk.Button(buttons, text=tr("Avbryt"), command=cancel).pack(side="left", padx=(0, px(6)))
    ttk.Button(buttons, text="OK", command=accept, style="Primary.TButton").pack(side="left")
    entry.bind("<Return>", accept)
    dialog.bind("<Escape>", cancel)
    dialog.protocol("WM_DELETE_WINDOW", cancel)
    center_window(dialog, owner)
    dialog.grab_set()
    entry.focus_force()
    owner.wait_window(dialog)
    return result[0] if result else None


def ask_ssh_prompt(parent, context, kind, host, *details):
    """Ask the user to verify a host key or supply a temporary SSH secret."""
    previous_grab = parent.grab_current()
    try:
        if kind == "trust":
            algorithm, fingerprint = details
            return dialogs.askyesno(
                tr("Verifiera serverns värdnyckel"),
                tr("{0} · {1}\n{2}:{3}\n\n{4}\n{5}\n\nStämmer fingeravtrycket med det du har fått från serverns administratör?", context, host.id, host.address, host.port, algorithm, fingerprint),
                parent=parent,
            )
        if kind == "password":
            return ask_secret(
                parent, tr("SSH-lösenord"), tr("Logga in på {0}", host.id),
                tr("{0}. Ange lösenordet eller engångskoden. Det sparas inte.", context), label=tr("Lösenord eller engångskod"),
            )
        return ask_secret(
            parent, tr("Nyckelns lösenfras"), tr("Lås upp nyckeln för {0}", host.id),
            tr("{0}. Lösenfrasen sparas inte.", context), label=tr("Lösenfras"),
        )
    finally:
        if previous_grab is not None and previous_grab.winfo_exists():
            previous_grab.grab_set()


class Tooltip:
    """Delayed hover/focus tooltip. ``text`` may be a string or a callable returning one (or None)."""

    def __init__(self, widget, text, *, delay=450, below=True):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.below = below
        self.window = None
        self.pending = None
        for event in ("<Enter>", "<FocusIn>"):
            widget.bind(event, self.schedule, add="+")
        for event in ("<Leave>", "<FocusOut>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self.hide, add="+")

    def schedule(self, _event=None):
        if self.pending is None and self.window is None:
            self.pending = self.widget.after(self.delay, self.show)

    def show(self, text=None, x=None, y=None):
        self.pending = None
        text = text if text is not None else (self.text() if callable(self.text) else self.text)
        if not text or not self.widget.winfo_exists():
            return
        self.hide()
        self.window = show_tip(self.widget, text, x, y, below=self.below)

    def hide(self, _event=None):
        if self.pending is not None:
            self.widget.after_cancel(self.pending)
            self.pending = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


def show_tip(widget, text, x=None, y=None, *, below=True):
    window = tk.Toplevel(widget, background=EDGE)
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    label = tk.Label(
        window, text=text, background=ELEVATED, foreground=SECONDARY, font=SMALL_FONT, justify="left",
        padx=px(8), pady=px(4), wraplength=px(420),
    )
    label.pack(padx=1, pady=1)
    window.update_idletasks()
    if x is None:
        x = widget.winfo_rootx()
        y = widget.winfo_rooty() + (widget.winfo_height() + px(4) if below else -window.winfo_reqheight() - px(4))
    right = widget.winfo_screenwidth() - px(8)
    x = max(px(4), min(x, right - window.winfo_reqwidth()))
    window.geometry(f"+{x}+{y}")
    return window


class TreeTooltip:
    """Row tooltips for a Treeview; ``describe(iid)`` returns the text for a row."""

    def __init__(self, tree, describe, *, delay=600):
        self.tree = tree
        self.describe = describe
        self.delay = delay
        self.row = None
        self.pending = None
        self.window = None
        tree.bind("<Motion>", self.motion, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<Destroy>"):
            tree.bind(event, self.hide, add="+")

    def motion(self, event):
        if event.state & 0x100:  # Mouse button held: a drag is in progress.
            self.hide()
            return
        row = self.tree.identify_row(event.y)
        if row == self.row:
            return
        self.hide()
        self.row = row
        if row:
            self.pending = self.tree.after(self.delay, lambda: self.show(row))

    def show(self, row):
        self.pending = None
        if not self.tree.exists(row):
            return
        text = self.describe(row)
        bounds = self.tree.bbox(row)
        if not text or not bounds:
            return
        x = self.tree.winfo_pointerx() + px(12)
        y = self.tree.winfo_rooty() + bounds[1] + bounds[3] + px(2)
        self.window = show_tip(self.tree, text, x, y)

    def hide(self, _event=None):
        if self.pending is not None:
            self.tree.after_cancel(self.pending)
            self.pending = None
        if self.window is not None:
            self.window.destroy()
            self.window = None
        if _event is not None and str(_event.type) != "Motion":
            self.row = None


class TreeHover:
    """Highlight the row under the pointer with the ``hover`` tag."""

    def __init__(self, tree):
        self.tree = tree
        self.row = ""
        tree.bind("<Motion>", self.motion, add="+")
        tree.bind("<Leave>", self.leave, add="+")

    def motion(self, event):
        row = self.tree.identify_row(event.y)
        if row != self.row:
            self.leave()
            self.row = row
            if row:
                self.tree.tk.call(self.tree, "tag", "add", "hover", (row,))

    def leave(self, _event=None):
        if self.row and self.tree.exists(self.row):
            self.tree.tk.call(self.tree, "tag", "remove", "hover", (self.row,))
        self.row = ""


class TreeFit:
    """Shorten the row names of a Treeview with "…" so they never run under its edge or a row mark.

    ``name(iid)`` gives a row's full name. ``reserve(iid)`` gives pixels to keep free at the row's right
    end, for example for a warning mark. With ``middle`` the name is shortened in the middle.
    """

    def __init__(self, tree, name, *, font_name, middle=False, reserve=None):
        self.tree = tree
        self.name = name
        self.font_name = font_name
        self.middle = middle
        self.reserve = reserve
        self.pending = False
        for sequence in ("<Configure>", "<<TreeviewOpen>>", "<<TreeviewClose>>"):
            tree.bind(sequence, lambda _event: self.schedule(), add="+")

    def schedule(self):
        if not self.pending:
            self.pending = True
            self.tree.after_idle(self.refresh)

    def refresh(self):
        self.pending = False
        if not self.tree.winfo_exists():
            return
        width = self.tree.winfo_width()
        if width <= 1:
            return
        style = ttk.Style(self.tree)
        indent = int(float(style.lookup(self.tree.cget("style") or "Treeview", "indent") or px(20)))
        shorten = fit_middle if self.middle else fit_text
        stack = [(iid, 0) for iid in self.tree.get_children()]
        while stack:
            iid, depth = stack.pop()
            stack.extend((child, depth + 1) for child in self.tree.get_children(iid))
            full = self.name(iid)
            if full is None:
                continue
            image = self.tree.item(iid, "image")
            image_width = int(self.tree.tk.call("image", "width", image[0])) if image else 0
            room = width - (depth + 1) * indent - image_width - px(10) - (self.reserve(iid) if self.reserve else 0)
            shown = shorten(self.font_name, full, room)
            if self.tree.item(iid, "text") != shown:
                self.tree.item(iid, text=shown)


def fit_text(font_name, text, width):
    """Truncate ``text`` with an ellipsis so it fits in ``width`` pixels."""
    measure = tkfont.nametofont(font_name).measure if isinstance(font_name, str) else font_name.measure
    if width <= 0:
        return ""
    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle].rstrip() + "…") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…" if low else "…"


def fit_middle(font_name, text, width):
    """Shorten ``text`` in the middle (``demo…node``) so it fits in ``width`` pixels.

    Server names often share a long start, so the end that tells them apart is kept.
    """
    measure = tkfont.nametofont(font_name).measure if isinstance(font_name, str) else font_name.measure
    if width <= 0:
        return ""
    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    best = "…"
    while low <= high:
        keep = (low + high) // 2
        head = (keep + 1) // 2
        tail = keep - head
        candidate = text[:head].rstrip() + "…" + (text[len(text) - tail:].lstrip() if tail else "")
        if measure(candidate) <= width:
            best, low = candidate, keep + 1
        else:
            high = keep - 1
    return best


def fit_label(label, font_name, text):
    """Keep ``label`` showing ``text`` (a string or a callable) shortened with "…" to the label's width.

    Returns a function that shows the current text again, for when it changes.
    """
    def refresh(_event=None):
        full = text() if callable(text) else text
        width = label.winfo_width()
        shown = full if width <= 1 else fit_text(font_name, full, width - px(2))
        if label.cget("text") != shown:
            label.configure(text=shown)

    label.bind("<Configure>", refresh, add="+")
    return refresh


def add_placeholder(entry, variable, text, *, style="Placeholder.TLabel"):
    """Grey hint text inside an empty ttk.Entry. ``text`` may be a callable; an empty hint shows nothing."""
    hint = ttk.Label(entry, style=style, anchor="w", cursor="xterm")
    hint.bind("<Button-1>", lambda _event: entry.focus_set())

    def update(*_):
        message = text() if callable(text) else text
        if variable.get() or not message:
            hint.place_forget()
        else:
            hint.configure(text=message)
            hint.place(x=px(9), rely=.5, anchor="w", relwidth=1, width=-px(14))

    variable.trace_add("write", update)
    update()
    return update


def copy_name(name, existing):
    used = {value.casefold() for value in existing}
    base = tr("{0} kopia", name)
    candidate = base
    index = 2
    while candidate.casefold() in used:
        candidate = f"{base} {index}"
        index += 1
    return candidate


def context_menu(parent):
    return ContextMenu(parent)


def popup_menu(menu, x, y):
    menu.show(x, y)
    return "break"


class MenuCombobox(ttk.Combobox):
    def __init__(self, parent, **options):
        super().__init__(parent, **options)
        self.menu = context_menu(self)
        for event in ("<Button-1>", "<Shift-Button-1>", "<Double-Button-1>", "<Triple-Button-1>"):
            self.bind(event, self.click)
        for event in ("<Down>", "<Alt-Down>", "<F4>"):
            self.bind(event, self.open_menu)

    def click(self, event):
        if self.instate(["readonly"]) or self.identify(event.x, event.y).endswith("downarrow"):
            return self.open_menu()
        return None

    def open_menu(self, _event=None):
        if self.instate(["disabled"]):
            return "break"
        self.focus_set()
        # Run the combobox's postcommand like Tk's own drop-down does, so callers can fill the values on open.
        refresh = str(self.cget("postcommand"))
        if refresh:
            self.tk.call(refresh)
        self.menu.clear()
        current = self.get()
        for value in self.cget("values"):
            self.menu.add_command(
                label=value or tr("(Ingen)"), command=lambda value=value: self.choose(value),
                icon="check" if value == current else "",
            )
        return popup_menu(self.menu, self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())

    def choose(self, value):
        self.set(value)
        self.event_generate("<<ComboboxSelected>>")


def bind_row_menu(tree, populate):
    menu = context_menu(tree)

    def show(event):
        if event.num == 3:
            iid = tree.identify_row(event.y)
            x, y = event.x_root, event.y_root
        else:
            iid = tree.focus()
            bounds = tree.bbox(iid) if iid else ()
            if not bounds:
                return None
            left, top, _, height = bounds
            x, y = tree.winfo_rootx() + left, tree.winfo_rooty() + top + height
        if not iid:
            return None
        if iid not in tree.selection():
            tree.selection_set(iid)
        tree.focus(iid)
        tree.focus_set()
        menu.clear()
        populate(menu, iid)
        return popup_menu(menu, x, y)

    for event in ("<Button-3>", "<Shift-F10>", "<Menu>"):
        tree.bind(event, show)
