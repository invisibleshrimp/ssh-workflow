"""Terminal settings shared by every terminal: font, size, colours, cursor and mouse behaviour.

They are saved in terminal.json next to settings.json and applied to open terminals at once.
"""
from __future__ import annotations

import json
import tkinter as tk
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from tkinter import font, ttk

from i18n import tr
from theme import BACKGROUND, center_window, native_window, px
from ui_actions import MenuCombobox

# 16 ANSI colours in the order black, red, green, yellow, blue, magenta, cyan, white, then the bright ones.
ANSI_NAMES = ("black", "red", "green", "brown", "blue", "magenta", "cyan", "white")


@dataclass(frozen=True)
class Scheme:
    background: str
    foreground: str
    cursor: str
    cursor_idle: str
    selection: str
    colors: tuple[str, ...]

    def palette(self):
        names = (*ANSI_NAMES, *("bright" + name for name in ANSI_NAMES))
        palette = dict(zip(names, self.colors))
        palette["bfightmagenta"] = palette["brightmagenta"]  # pyte spells this colour name with a typo.
        return palette


SCHEMES = {
    "Nord": Scheme("#2e3440", "#d8dee9", "#d8dee9", "#4c566a", "#434c5e", (
        "#3b4252", "#bf616a", "#a3be8c", "#ebcb8b", "#81a1c1", "#b48ead", "#88c0d0", "#e5e9f0",
        "#4c566a", "#bf616a", "#a3be8c", "#ebcb8b", "#81a1c1", "#b48ead", "#8fbcbb", "#eceff4")),
    "Klassisk mörk": Scheme("#0c0c0c", "#cccccc", "#cccccc", "#555555", "#264f78", (
        "#0c0c0c", "#c50f1f", "#13a10e", "#c19c00", "#0037da", "#881798", "#3a96dd", "#cccccc",
        "#767676", "#e74856", "#16c60c", "#f9f1a5", "#3b78ff", "#b4009e", "#61d6d6", "#f2f2f2")),
    "Solarized mörk": Scheme("#002b36", "#93a1a1", "#93a1a1", "#586e75", "#073642", (
        "#073642", "#dc322f", "#859900", "#b58900", "#268bd2", "#d33682", "#2aa198", "#eee8d5",
        "#586e75", "#cb4b16", "#859900", "#b58900", "#268bd2", "#6c71c4", "#2aa198", "#fdf6e3")),
    "Dracula": Scheme("#282a36", "#f8f8f2", "#f8f8f2", "#6272a4", "#44475a", (
        "#21222c", "#ff5555", "#50fa7b", "#f1fa8c", "#bd93f9", "#ff79c6", "#8be9fd", "#f8f8f2",
        "#6272a4", "#ff6e6e", "#69ff94", "#ffffa5", "#d6acff", "#ff92df", "#a4ffff", "#ffffff")),
    "Ljus": Scheme("#fafafa", "#383a42", "#383a42", "#a0a1a7", "#d7dae0", (
        "#383a42", "#e45649", "#50a14f", "#986801", "#4078f2", "#a626a4", "#0184bc", "#a0a1a7",
        "#696c77", "#e45649", "#50a14f", "#986801", "#4078f2", "#a626a4", "#0184bc", "#ffffff")),
}
FAMILIES = ("JetBrains Mono", "Cascadia Mono", "Cascadia Code", "Consolas", "Lucida Console", "Courier New")
SIZES = tuple(range(8, 25))
CURSORS = {"block": "Block", "underline": "Understruken"}
SPACINGS = {0: "Tätt", 1: "Normalt", 3: "Luftigt"}
SCROLLBACK = (1000, 1500, 5000, 10000, 20000)


@dataclass(frozen=True)
class TerminalSettings:
    family: str = "JetBrains Mono"
    size: int = 11
    scheme: str = "Nord"
    cursor: str = "block"
    spacing: int = 1
    scrollback: int = 1500
    copy_on_select: bool = True
    right_click_paste: bool = True
    confirm_paste: bool = True

    def colors(self):
        return SCHEMES.get(self.scheme, SCHEMES["Nord"])

    def cleaned(self):
        """Unknown or out-of-range values (for example from an edited file) fall back to the defaults."""
        default = TerminalSettings()
        values = {}
        for field in fields(self):
            value = getattr(self, field.name)
            values[field.name] = value if isinstance(value, type(getattr(default, field.name))) else getattr(
                default, field.name)
        if not values["family"].strip():
            values["family"] = default.family
        values["size"] = min(max(values["size"], SIZES[0]), SIZES[-1])
        if values["scheme"] not in SCHEMES:
            values["scheme"] = default.scheme
        if values["cursor"] not in CURSORS:
            values["cursor"] = default.cursor
        if values["spacing"] not in SPACINGS:
            values["spacing"] = default.spacing
        values["scrollback"] = min(max(values["scrollback"], 100), 50000)
        return TerminalSettings(**values)


def load(path: Path) -> TerminalSettings:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return TerminalSettings()
    if not isinstance(data, dict):
        return TerminalSettings()
    known = {field.name for field in fields(TerminalSettings)}
    return TerminalSettings(**{key: value for key, value in data.items() if key in known}).cleaned()


def save(path: Path, settings: TerminalSettings):
    path.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")


def available_families(widget):
    installed = {name.casefold() for name in font.families(widget)}
    return [name for name in FAMILIES if name.casefold() in installed]


SAMPLE = (
    ("demo@server.example", "prompt"), (":", ""), ("~", "path"), ("$ ", ""), ("ls -l --color\n", ""),
    ("drwxr-xr-x ", ""), ("logs", "dir"), ("\n", ""), ("-rwxr-xr-x ", ""), ("backup.sh", "exe"), ("\n", ""),
    ("ERROR", "error"), (" disk 91 %  ", ""), ("WARNING", "warning"), (" swap\n", ""),
    ("demo@server.example", "prompt"), (":", ""), ("~", "path"), ("$ ", ""), (" ", "cursor"),
)


class TerminalSettingsPanel(ttk.Frame):
    """Edit the shared terminal settings and preview the result before saving."""

    def __init__(self, parent, settings, on_save, on_cancel=None, *, save_message=None):
        super().__init__(parent, style="Page.TFrame")
        self.on_save = on_save
        self.save_message = save_message
        self.settings = settings

        controls = ttk.Frame(self, padding=(px(14), px(9)), style="Card.TFrame")
        controls.pack(fill="x", pady=(0, px(10)))
        for column in range(2):
            controls.columnconfigure(column, weight=1, uniform="terminal_settings")
        families = available_families(self) or [settings.family]
        if settings.family not in families:
            families.insert(0, settings.family)
        self.family = self.choice(controls, 0, 0, tr("Typsnitt"), families, settings.family)
        self.size = self.choice(controls, 0, 1, tr("Storlek"), [str(size) for size in SIZES], str(settings.size))
        self.scheme = self.choice(controls, 1, 0, tr("Färgschema"), [tr(name) for name in SCHEMES], tr(settings.scheme))
        self.cursor = self.choice(controls, 1, 1, tr("Markör"), [tr(name) for name in CURSORS.values()],
                                  tr(CURSORS[settings.cursor]))
        self.spacing = self.choice(controls, 2, 0, tr("Radavstånd"), [tr(name) for name in SPACINGS.values()],
                                   tr(SPACINGS[settings.spacing]))
        self.scrollback = self.choice(controls, 2, 1, tr("Historik"), [tr("{0} rader", lines) for lines in SCROLLBACK],
                                      tr("{0} rader", settings.scrollback))

        mouse = ttk.Frame(self, padding=(px(14), px(7)), style="Card.TFrame")
        mouse.pack(fill="x", pady=(0, px(10)))
        self.copy_on_select = tk.BooleanVar(self, value=settings.copy_on_select)
        self.right_click_paste = tk.BooleanVar(self, value=settings.right_click_paste)
        self.confirm_paste = tk.BooleanVar(self, value=settings.confirm_paste)
        for variable, text in (
            (self.copy_on_select, tr("Kopiera markerad text när musknappen släpps")),
            (self.right_click_paste, tr("Högerklick klistrar in (annars öppnas menyn)")),
            (self.confirm_paste, tr("Fråga innan flera rader klistras in")),
        ):
            ttk.Checkbutton(mouse, text=text, variable=variable, command=self.update_preview).pack(
                anchor="w", pady=px(1),
            )

        ttk.Label(self, text=tr("Förhandsvisning"), style="PageField.TLabel").pack(anchor="w", pady=(0, px(4)))
        screen = ttk.Frame(self, padding=px(4), style="Well.TFrame")
        screen.pack(fill="both", expand=True)
        self.preview_font = font.Font(self, family=settings.family, size=settings.size)
        self.preview = tk.Text(screen, height=5, width=1, wrap="none", borderwidth=0, highlightthickness=0,
                               padx=px(12), pady=px(8), font=self.preview_font, cursor="arrow")
        self.preview.pack(fill="both", expand=True)

        footer = ttk.Frame(self, style="Page.TFrame")
        footer.pack(fill="x", pady=(px(11), 0))
        ttk.Button(footer, text=tr("Återställ standard"), style="Ghost.TButton", command=self.reset).pack(side="left")
        ttk.Button(footer, text=tr("Spara"), style="Compact.Primary.TButton", command=self.save).pack(side="right")
        if save_message:
            self.save_status = ttk.Label(footer, style="Context.TLabel")
            self.save_status.pack(side="right", padx=(0, px(8)))
        if on_cancel is not None:
            ttk.Button(footer, text=tr("Avbryt"), style="Compact.TButton", command=on_cancel).pack(
                side="right", padx=(0, px(6)),
            )
        self.update_preview()

    def choice(self, page, row, column, label, values, current):
        field = ttk.Frame(page)
        field.grid(row=row, column=column, sticky="ew", padx=(0, px(12)) if column == 0 else 0, pady=px(4))
        ttk.Label(field, text=label, style="Field.TLabel").pack(anchor="w", pady=(0, px(3)))
        box = MenuCombobox(field, values=values, state="readonly", width=19)
        box.set(current)
        box.pack(fill="x")
        box.bind("<<ComboboxSelected>>", lambda _event: self.update_preview())
        return box

    def chosen(self):
        scheme = next(name for name in SCHEMES if tr(name) == self.scheme.get())
        cursor = next(key for key, name in CURSORS.items() if tr(name) == self.cursor.get())
        spacing = next(key for key, name in SPACINGS.items() if tr(name) == self.spacing.get())
        return replace(
            self.settings, family=self.family.get(), size=int(self.size.get()), scheme=scheme,
            cursor=cursor, spacing=spacing, scrollback=int(self.scrollback.get().split()[0]),
            copy_on_select=self.copy_on_select.get(), right_click_paste=self.right_click_paste.get(),
            confirm_paste=self.confirm_paste.get(),
        )

    def update_preview(self):
        settings = self.chosen()
        scheme = settings.colors()
        palette = scheme.palette()
        self.preview_font.configure(family=settings.family, size=settings.size)
        self.preview.configure(
            state="normal", background=scheme.background, foreground=scheme.foreground,
            spacing1=settings.spacing, spacing3=settings.spacing,
        )
        for tag, color in (("prompt", palette["brightgreen"]), ("path", palette["brightblue"]),
                           ("dir", palette["blue"]), ("exe", palette["green"]), ("error", palette["red"]),
                           ("warning", palette["brown"])):
            self.preview.tag_configure(tag, foreground=color)
        if settings.cursor == "block":
            self.preview.tag_configure("cursor", background=scheme.cursor, underline=False)
        else:
            self.preview.tag_configure("cursor", background="", underline=True, foreground=scheme.cursor)
        self.preview.delete("1.0", "end")
        for text, tag in SAMPLE:
            self.preview.insert("end", text, (tag,) if tag else ())
        self.preview.configure(state="disabled")

    def reset(self):
        default = TerminalSettings()
        self.family.set(default.family if default.family in self.family.cget("values") else self.family.get())
        self.size.set(str(default.size))
        self.scheme.set(tr(default.scheme))
        self.cursor.set(tr(CURSORS[default.cursor]))
        self.spacing.set(tr(SPACINGS[default.spacing]))
        self.scrollback.set(tr("{0} rader", default.scrollback))
        self.copy_on_select.set(default.copy_on_select)
        self.right_click_paste.set(default.right_click_paste)
        self.confirm_paste.set(default.confirm_paste)
        self.update_preview()

    def save(self):
        settings = self.chosen().cleaned()
        self.on_save(settings)
        self.settings = settings
        if self.save_message:
            self.save_status.configure(text=self.save_message)


class TerminalSettingsDialog(TerminalSettingsPanel):
    """Standalone terminal settings from a terminal's context menu."""

    def __init__(self, parent, settings, on_save):
        window = self.window = tk.Toplevel(parent, background=BACKGROUND)
        window.withdraw()
        native_window(window)
        window.title(tr("Terminalinställningar"))
        if parent.winfo_viewable():
            window.transient(parent)
        page = ttk.Frame(window, padding=px(18), style="Page.TFrame")
        page.pack(fill="both", expand=True)
        ttk.Label(page, text=tr("Terminalinställningar"), style="Title.TLabel").pack(anchor="w")
        ttk.Label(page, text=tr("Gäller alla terminaler, även de som redan är öppna, och sparas till nästa start."),
                  style="Context.TLabel", wraplength=px(410), justify="left").pack(anchor="w", pady=(px(2), px(12)))

        def finish(chosen):
            on_save(chosen)
            window.destroy()

        super().__init__(page, settings, finish, on_cancel=window.destroy)
        self.pack(fill="both", expand=True)
        window.bind("<Escape>", lambda _event: window.destroy())
        window.bind("<Return>", lambda _event: self.save())
        center_window(window, parent)
        window.grab_set()
        self.family.focus_set()
