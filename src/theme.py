"""Central design system: colour tokens, type scale, spacing and ttk styles.

Every module imports its colours and fonts from here. Font constants are Tk named
fonts, created by ``apply_theme`` so the best available Windows font is used and
all text scales with the display's DPI.
"""
from __future__ import annotations

import sys
from pathlib import Path
import tkinter as tk
from functools import lru_cache
from tkinter import font, ttk

from icons import icon_set, ui_scale

# --- Colour tokens -----------------------------------------------------------
# Surfaces, darkest to lightest.
BACKGROUND = "#0d1117"      # workspace canvas
WELL = "#0a0d12"            # inputs, code and output wells
TERMINAL_BACKGROUND = "#2e3440"  # Nord, only for the terminal.
TERMINAL_EDGE = "#3b4252"
SIDEBAR = "#151a21"         # navigation sidebar
SURFACE = "#161b22"         # dialogs, expanded cells, panels
ELEVATED = "#1c2128"        # raised controls, menus
HOVER = "#21272f"           # hover on any surface
SIDEBAR_HOVER = "#1d232b"
SELECTED = "#173129"        # selected row while its list has keyboard focus
SELECTED_INACTIVE = "#232a33"
ALTERNATE = "#11161c"
STATUSBAR = "#0a0d12"

# Lines.
EDGE = "#30363d"            # control borders
SEPARATOR = "#222830"       # dividers between regions and rows
EDGE_HOVER = "#444c56"

# Text.
TEXT = "#e6edf3"
SECONDARY = "#b1bac4"
MUTED = "#9da7b3"
DIM = "#7d8590"
FAINT = "#545d68"           # disabled text
SELECT_TEXT = "#f4f6fb"

# Accent and status.
ACCENT = "#10b981"          # fills: primary buttons, focus rings, selection marks
ACCENT_HOVER = "#34d399"
ACCENT_PRESSED = "#059669"
ACCENT_TEXT = "#3ddc97"     # accent text and icons on dark surfaces
ON_ACCENT = "#03140d"
SUCCESS = "#3fb950"
WARNING = "#d29922"
ERROR = "#f85149"
ERROR_TEXT = "#ff8c84"
INFO = "#58a6ff"
CONNECTING = "#e3b341"
DISCONNECTED = "#6e7681"
ERROR_TINT = "#24171a"

# Script syntax (restrained, readable on WELL).
CODE_TEXT = "#d1d9e0"
CODE_COMMENT = "#768390"
CODE_KEYWORD = "#f47067"
CODE_STRING = "#96d0ff"
CODE_VARIABLE = "#f69d50"
CODE_NUMBER = "#6cb6ff"
CODE_COMMAND = "#7ee2b8"
CODE_OPERATOR = "#adbac7"
CODE_REGEX = "#dcbdfb"

# --- Type scale (Tk point sizes; 10 pt is 13.3 px at 100 % scaling) -----------
FONT = "SSH.Body"
SMALL_FONT = "SSH.Small"
SEMIBOLD = "SSH.BodyStrong"
SMALL_SEMIBOLD = "SSH.SmallStrong"
CAPTION = "SSH.Caption"
TITLE_FONT = "SSH.Title"
HEADING_FONT = "SSH.Heading"
MONO = "SSH.Mono"
SEMIBOLD_MONO = "SSH.MonoStrong"
SMALL_MONO = "SSH.MonoSmall"
TERMINAL_FONT = "SSH.TerminalMono"

UI_FAMILIES = ("Segoe UI Variable Text", "Segoe UI")
UI_STRONG_FAMILIES = ("Segoe UI Variable Text Semibold", "Segoe UI Semibold")
MONO_FAMILIES = ("Cascadia Mono", "Consolas", "Courier New")
# The terminal prefers the rounded coding fonts of macOS-style terminals when they are installed.
TERMINAL_FAMILIES = ("JetBrains Mono", "SF Mono", "Menlo", "Cascadia Code", "Cascadia Mono", "Consolas",
                     "Courier New")

# --- Spacing, radii and sizes (logical pixels at 100 % scaling) --------------
SPACE = {1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24}
RADIUS_SMALL = 4
RADIUS = 6
RADIUS_LARGE = 8
ROW_HEIGHT = 26
CONTROL_HEIGHT = 30
SCALE = 1.0


def px(value):
    """Scale a logical pixel value with the Windows display scaling."""
    return round(value * SCALE)


@lru_cache(maxsize=32)
def rounded_coverage(size, radius, border):
    def inside(x, y, inset):
        if not (inset <= x < size - inset and inset <= y < size - inset):
            return False
        dx = max(0, radius - x, x - (size - radius))
        dy = max(0, radius - y, y - (size - radius))
        return dx * dx + dy * dy <= (radius - inset) ** 2

    samples = (0.125, 0.375, 0.625, 0.875)
    half = (size + 1) // 2
    coverage = []
    for y in range(half):
        row = []
        for x in range(half):
            weights = [0, 0, 0]
            for sy in samples:
                for sx in samples:
                    i = 0
                    if inside(x + sx, y + sy, 0):
                        i = 2 if not border or inside(x + sx, y + sy, border) else 1
                    weights[i] += 1
            row.append(tuple(weights))
        coverage.append(tuple(row))
    return tuple(
        tuple(coverage[min(y, size - y - 1)][min(x, size - x - 1)] for x in range(size))
        for y in range(size)
    )


def rounded_tile(root, size, radius, fill, line, outside, *, border=1):
    image = tk.PhotoImage(master=root, width=size, height=size)
    color = [tuple(bytes.fromhex(value[1:])) for value in (outside, line, fill)]
    coverage = rounded_coverage(size, radius, border)
    pixels = {}
    for weights in {weights for row in coverage for weights in row}:
        pixel = tuple(
            round(sum(c[channel] * weight for c, weight in zip(color, weights)) / 16)
            for channel in range(3)
        )
        pixels[weights] = "#%02x%02x%02x" % pixel
    image.put(" ".join("{" + " ".join(pixels[weights] for weights in row) + "}" for row in coverage))
    return image


def expand_tile(root, tile, radius, size):
    width, height = size
    image = tk.PhotoImage(master=root, width=width, height=height)
    small = tile.width()

    def slices(length):
        return (
            (0, radius, 0, 1),
            (radius, radius + 1, radius, length - 2 * radius),
            (small - radius, small, length - radius, 1),
        )

    for left, right, x, zoom_x in slices(width):
        for top, bottom, y, zoom_y in slices(height):
            image.tk.call(
                str(image), "copy", str(tile), "-from", left, top, right, bottom,
                "-to", x, y, "-zoom", zoom_x, zoom_y,
            )
    return image


def underline_tile(root, fill, line, thickness, size=(64, 32)):
    width, height = size
    image = tk.PhotoImage(master=root, width=width, height=height)
    image.put(fill, to=(0, 0, width, height))
    if thickness:
        image.put(line, to=(0, height - thickness, width, height))
    return image


def enable_windows_dpi():
    if sys.platform == "win32":
        from ctypes import windll

        # Set system DPI awareness before Tk creates any windows.
        windll.user32.SetProcessDPIAware()


def center_window(window, owner=None, size=None):
    """Place a dialog in the middle of the app window (or the screen when the app is hidden).

    With ``size`` the window gets that size and can be placed before it is built. Without it the
    caller withdraws the window first; it is measured, placed and then shown, so it never flashes
    somewhere else.
    """
    anchor = (owner or window.master or window).winfo_toplevel()
    main = anchor._root()
    if main.winfo_viewable() and main.state() != "iconic":
        anchor = main
    if size is None:
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
    else:
        width, height = size
    if anchor.winfo_viewable():
        # Geometry places the outer frame; take off the border and title bar (same as the app's own).
        border, title = anchor.winfo_rootx() - anchor.winfo_x(), anchor.winfo_rooty() - anchor.winfo_y()
        x = anchor.winfo_rootx() + (anchor.winfo_width() - width) // 2 - border
        y = anchor.winfo_rooty() + (anchor.winfo_height() - height) // 2 - title
        # Keep the title bar reachable when the dialog is taller than the app window.
        y = max(y, min(anchor.winfo_rooty(), 0))
    else:
        x = (window.winfo_screenwidth() - width) // 2
        y = max(0, (window.winfo_screenheight() - height) // 2)
    window.geometry(f"{width}x{height}+{x}+{y}" if size else f"+{x}+{y}")
    if size is None:
        window.deiconify()
        window.lift()


def native_window(window, *, enabled=None):
    if sys.platform != "win32":
        return

    def apply(event):
        if event.widget is not window or (enabled is not None and not enabled()):
            return
        import ctypes as ct
        from ctypes import wintypes as wt

        user = ct.WinDLL("user32")
        user.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        user.GetAncestor.restype = wt.HWND
        handle = user.GetAncestor(window.winfo_id(), 2)
        dwm = ct.WinDLL("dwmapi")
        dwm.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD]
        dwm.DwmSetWindowAttribute.restype = ct.c_long
        dark = wt.BOOL(1)
        if dwm.DwmSetWindowAttribute(handle, 20, ct.byref(dark), ct.sizeof(dark)):
            dwm.DwmSetWindowAttribute(handle, 19, ct.byref(dark), ct.sizeof(dark))
        rounded = ct.c_int(2)
        dwm.DwmSetWindowAttribute(handle, 33, ct.byref(rounded), ct.sizeof(rounded))
        caption = STATUSBAR if window.winfo_toplevel() is window and window.master is None else SURFACE
        for attribute, value in ((34, EDGE), (35, caption), (36, TEXT)):
            color = wt.DWORD(int.from_bytes(bytes.fromhex(value[1:]), "little"))
            dwm.DwmSetWindowAttribute(handle, attribute, ct.byref(color), ct.sizeof(color))

    window.bind("<Map>", apply, add="+")


FONT_FOLDER = Path(__file__).with_name("fonts")


@lru_cache(maxsize=1)
def load_bundled_fonts():
    """Make the bundled fonts (JetBrains Mono for the terminal) usable by this process only.

    Nothing is installed in Windows; the fonts disappear when the app closes. Returns how many loaded.
    """
    if sys.platform != "win32" or not FONT_FOLDER.is_dir():
        return 0
    import ctypes as ct

    gdi = ct.WinDLL("gdi32")
    gdi.AddFontResourceExW.argtypes = [ct.c_wchar_p, ct.c_uint, ct.c_void_p]
    private = 0x10  # FR_PRIVATE
    return sum(bool(gdi.AddFontResourceExW(str(path), private, None)) for path in sorted(FONT_FOLDER.glob("*.ttf")))


def first_family(root, candidates):
    available = {name.casefold() for name in font.families(root)}
    return next((name for name in candidates if name.casefold() in available), candidates[-1])


def create_fonts(root):
    load_bundled_fonts()
    ui = first_family(root, UI_FAMILIES)
    strong = first_family(root, UI_STRONG_FAMILIES)
    mono = first_family(root, MONO_FAMILIES)
    strong_weight = "normal" if "semibold" in strong.casefold() else "bold"
    if strong_weight == "bold":
        strong = ui
    # Keep the Font objects alive: Tk deletes a named font when its creator is collected.
    fonts = root.__dict__.setdefault("_theme_fonts", {})
    for name, family, size, weight in (
        (FONT, ui, 10, "normal"),
        (SMALL_FONT, ui, 9, "normal"),
        (SEMIBOLD, strong, 10, strong_weight),
        (SMALL_SEMIBOLD, strong, 9, strong_weight),
        (CAPTION, strong, 8, strong_weight),
        (HEADING_FONT, strong, 11, strong_weight),
        (TITLE_FONT, strong, 13, strong_weight),
        (MONO, mono, 10, "normal"),
        (SEMIBOLD_MONO, mono, 10, "bold"),
        (SMALL_MONO, mono, 9, "normal"),
        (TERMINAL_FONT, first_family(root, TERMINAL_FAMILIES), 11, "normal"),
    ):
        if name in fonts:
            fonts[name].configure(family=family, size=size, weight=weight)
        else:
            fonts[name] = font.Font(root, name=name, family=family, size=size, weight=weight)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
        font.nametofont(name, root=root).configure(family=ui, size=10)
    font.nametofont("TkFixedFont", root=root).configure(family=mono, size=10)


def apply_theme(root):
    global SCALE
    SCALE = ui_scale(root)
    create_fonts(root)
    line_height = font.nametofont(FONT, root=root).metrics("linespace")

    style = ttk.Style(root)
    if "ssh-dark" not in style.theme_names():
        style.theme_create("ssh-dark", parent="clam")
    style.theme_use("ssh-dark")
    root.configure(background=BACKGROUND)
    root.option_add("*TCombobox*Listbox.background", WELL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECTED)
    root.option_add("*TCombobox*Listbox.selectForeground", SELECT_TEXT)

    style.configure(
        ".", font=FONT, background=SURFACE, foreground=TEXT, darkcolor=SURFACE, lightcolor=SURFACE,
        bordercolor=EDGE, troughcolor=SURFACE, focuscolor=ACCENT, selectbackground=SELECTED,
        selectforeground=SELECT_TEXT, insertcolor=TEXT,
    )
    style.map(".", foreground=[("disabled", FAINT)])
    style.configure("TFrame", background=SURFACE)
    style.configure("Page.TFrame", background=BACKGROUND)
    style.configure("Status.TFrame", background=STATUSBAR)
    style.configure("TLabel", background=SURFACE, foreground=TEXT)
    style.configure("Section.TLabel", font=HEADING_FONT)
    style.configure("Field.TLabel", font=SMALL_SEMIBOLD, foreground=MUTED)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Hint.TLabel", foreground=MUTED, font=SMALL_FONT)
    style.configure("DialogTitle.TLabel", font=HEADING_FONT, foreground=TEXT)
    style.configure("SettingsNav.TLabel", background=SIDEBAR, font=HEADING_FONT, foreground=TEXT)
    style.configure("SettingsPath.TLabel", background=WELL, font=SMALL_MONO, foreground=MUTED)
    style.configure("Status.TLabel", background=STATUSBAR, foreground=MUTED, font=SMALL_FONT)
    style.configure("StatusIcon.TLabel", background=STATUSBAR)
    style.configure("TPanedwindow", background=BACKGROUND, borderwidth=0)
    style.configure("Sash", sashthickness=px(5), gripcount=0, background=BACKGROUND, sashpad=0)
    style.configure("TSeparator", background=SEPARATOR, lightcolor=SEPARATOR, darkcolor=SEPARATOR, bordercolor=SEPARATOR)
    style.configure(
        "FileTransfer.Horizontal.TProgressbar", background=SUCCESS, troughcolor=WELL,
        bordercolor=EDGE, lightcolor=SUCCESS, darkcolor=SUCCESS, thickness=px(12),
    )

    images = []
    root._theme_images = images
    corner = px(RADIUS)

    def tile(radius, colors, outside=SURFACE, *, size=(128, 40)):
        fill, line = colors
        corners = rounded_tile(root, radius * 2 + 3, radius, fill, line, outside)
        # Tk tiles the center and edges instead of stretching them at draw time.
        image = expand_tile(root, corners, radius, size)
        images.append(image)
        return image

    def underline(fill, line, thickness):
        image = underline_tile(root, fill, line, thickness)
        images.append(image)
        return image

    for name, background, colors, radius in (
        ("Panel", BACKGROUND, (SURFACE, SEPARATOR), px(RADIUS_LARGE)),
        ("Well", BACKGROUND, (WELL, SEPARATOR), corner),
        ("DialogWell", SURFACE, (WELL, EDGE), corner),
        ("Card", BACKGROUND, (SURFACE, SEPARATOR), corner),
        ("TerminalScreen", BACKGROUND, (TERMINAL_BACKGROUND, TERMINAL_EDGE), corner),
        ("ClosedCard", BACKGROUND, (BACKGROUND, BACKGROUND), corner),
        ("Search", SIDEBAR, (WELL, EDGE), px(5)),
        ("SearchHover", SIDEBAR, (WELL, EDGE_HOVER), px(5)),
        ("SearchFocus", SIDEBAR, (WELL, ACCENT), px(5)),
    ):
        element = f"ssh.{name}"
        minimum = radius * 2 + 3
        style.element_create(
            element, "image", tile(radius, colors, background, size=(240, 240)),
            border=radius, sticky="nsew", width=minimum, height=minimum,
        )
        style.layout(f"{name}.TFrame", [(element, {"sticky": "nsew"})])

    # Buttons: one element per visual variant and per surface it sits on, so the
    # anti-aliased corners blend with the real background.
    secondary = (
        (ELEVATED, EDGE), (HOVER, EDGE_HOVER), (SURFACE, EDGE_HOVER), (None, SEPARATOR), TEXT,
    )
    primary = (
        (ACCENT, ACCENT), (ACCENT_HOVER, ACCENT_HOVER), (ACCENT_PRESSED, ACCENT_PRESSED), (None, SEPARATOR), ON_ACCENT,
    )
    danger = (
        (None, EDGE), (ERROR_TINT, "#6e3a3a"), ("#2c1a1d", "#8f4a4a"), (None, SEPARATOR), ERROR_TEXT,
    )
    ghost = (
        (None, None), (None, None), (None, None), (None, None), MUTED,
    )
    button_specs = (
        ("TButton", secondary, SURFACE), ("Primary.TButton", primary, SURFACE), ("Danger.TButton", danger, SURFACE),
        ("Compact.TButton", secondary, BACKGROUND), ("Compact.Primary.TButton", primary, BACKGROUND),
        ("Compact.Danger.TButton", danger, BACKGROUND), ("Cell.TButton", secondary, SURFACE),
        ("StatusTab.TButton", secondary, STATUSBAR),
        ("Ghost.TButton", ghost, BACKGROUND), ("CardGhost.TButton", ghost, SURFACE),
        ("PillHead.TButton", ghost, BACKGROUND),
        ("Icon.TButton", ghost, SIDEBAR), ("Sidebar.TButton", ghost, SIDEBAR),
        ("SettingsNav.TButton", ghost, SIDEBAR),
        ("SettingsActive.TButton", ((SELECTED, SELECTED), (SELECTED, ACCENT_PRESSED), (SELECTED, SELECTED),
                                     (None, SEPARATOR), ACCENT_TEXT), SIDEBAR, px(RADIUS)),
        ("Terminal.TButton", ghost, TERMINAL_BACKGROUND), ("TerminalDanger.TButton", danger, TERMINAL_BACKGROUND),
        # Round toggles ("pills"), e.g. the servers of one quick action run.
        ("Pill.TButton", ((None, EDGE), (HOVER, EDGE_HOVER), (HOVER, EDGE_HOVER), (None, SEPARATOR), MUTED),
         BACKGROUND, px(12)),
        ("PillOn.TButton", (("#11291f", ACCENT_PRESSED), ("#163628", ACCENT), ("#0e2219", ACCENT), (None, SEPARATOR),
                            ACCENT_TEXT), BACKGROUND, px(12)),
    )
    for name, (regular, hover, pressed, disabled, foreground), background, *shape in button_specs:
        is_ghost = regular == (None, None)
        hover_fill = SIDEBAR_HOVER if background == SIDEBAR else HOVER

        def colors(pair, raised=False):
            fill, line = pair
            if is_ghost:
                fill = line = hover_fill if raised else background
            return (fill or background, line or fill or background)

        radius = shape[0] if shape else px(5)
        regular_tile = tile(radius, colors(regular), background)
        element = "ssh." + name
        style.element_create(
            element, "image", regular_tile,
            ("disabled", tile(radius, colors(disabled), background)),
            ("pressed", tile(radius, colors(pressed, True), background)),
            ("focus", tile(radius, (colors(regular)[0], ACCENT), background)),
            ("active", tile(radius, colors(hover, True), background)),
            border=radius + 1, padding=0, sticky="nsew", width=radius * 2 + 3, height=radius * 2 + 3,
        )
        style.layout(name, [
            (element, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [
                    ("Button.label", {"sticky": "nsew"}),
                ]}),
            ]}),
        ])
        style.configure(
            name, foreground=foreground, font=SEMIBOLD, padding=(px(14), px(6)), anchor="center",
            background=background,
        )
        active = TEXT if is_ghost else (ON_ACCENT if foreground == ON_ACCENT else foreground)
        style.map(name, foreground=[("disabled", FAINT), ("active", active), ("focus", active)])
    for name in ("Compact.TButton", "Compact.Primary.TButton", "Compact.Danger.TButton", "Cell.TButton"):
        style.configure(name, padding=(px(10), px(5)), font=SMALL_SEMIBOLD)
    style.configure("Cell.TButton", padding=(px(9), px(3)))
    style.configure("StatusTab.TButton", padding=(px(7), px(2)), font=SMALL_FONT)
    style.configure("Ghost.TButton", padding=(px(8), px(4)), font=SMALL_SEMIBOLD)
    style.configure("CardGhost.TButton", padding=(px(4), px(3)), font=SMALL_SEMIBOLD)
    # The Kör mot heading above server pills: a quiet label that folds the pills away.
    style.configure("PillHead.TButton", padding=(px(2), px(2), px(6), px(2)), font=SMALL_SEMIBOLD, foreground=MUTED)
    style.configure("Icon.TButton", padding=(px(4), px(4)), font=SMALL_SEMIBOLD)
    for name in ("SettingsNav.TButton", "SettingsActive.TButton"):
        style.configure(name, anchor="w", padding=(px(12), px(9)))
    for name in ("Pill.TButton", "PillOn.TButton"):
        style.configure(name, padding=(px(10), px(4), px(12), px(4)), font=SMALL_SEMIBOLD)
    style.map("PillOn.TButton", foreground=[("disabled", FAINT), ("active", TEXT), ("focus", TEXT)])
    style.configure("Sidebar.TButton", padding=(px(8), px(4)), font=SMALL_FONT, foreground=SECONDARY)
    for name in ("Terminal.TButton", "TerminalDanger.TButton"):
        style.configure(name, padding=(px(8), px(3)), font=SMALL_SEMIBOLD)
    style.configure("TerminalBar.TFrame", background=TERMINAL_BACKGROUND)
    style.configure("TerminalStatus.TLabel", background=TERMINAL_BACKGROUND, foreground="#d8dee9", font=SMALL_SEMIBOLD)
    style.configure("TerminalTarget.TLabel", background=TERMINAL_BACKGROUND, foreground="#81a1c1", font=SMALL_MONO)
    style.configure("TerminalIcon.TLabel", background=TERMINAL_BACKGROUND)

    # Keyboard hint written inside the search field (⌃ K), or a clear button while searching.
    kbd = "ssh.Kbd"
    style.element_create(
        kbd, "image", tile(px(4), (WELL, WELL), WELL),
        ("focus", tile(px(4), (WELL, ACCENT), WELL)),
        border=px(4) + 1, sticky="nsew", width=px(4) * 2 + 3, height=px(4) * 2 + 3,
    )
    style.layout("Kbd.TButton", [
        (kbd, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]}),
        ]}),
    ])
    style.configure("Kbd.TButton", font=SMALL_SEMIBOLD, foreground=DIM, padding=(px(3), px(1)), background=WELL)
    style.map("Kbd.TButton", foreground=[("active", TEXT)])
    clear = "ssh.Clear"
    style.element_create(
        clear, "image", tile(px(4), (WELL, WELL), WELL),
        ("active", tile(px(4), (HOVER, HOVER), WELL)), ("focus", tile(px(4), (WELL, ACCENT), WELL)),
        border=px(4) + 1, sticky="nsew", width=px(4) * 2 + 3, height=px(4) * 2 + 3,
    )
    style.layout("Clear.TButton", [
        (clear, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]}),
        ]}),
    ])
    style.configure("Clear.TButton", padding=(px(2), px(2)), background=WELL)

    # Workspace tabs: flat labels with an accent underline for the active page.
    style.layout("Workspace.TNotebook", [])
    style.layout("Workspace.TNotebook.Tab", [])
    style.configure("Workspace.TNotebook", borderwidth=0, tabmargins=(0, 0, 0, 0), padding=0)
    style.configure("Workspace.TNotebook.Tab", padding=0)
    line = max(2, px(2))
    for name, ground in (("PinnedTab", BACKGROUND), ("TerminalTab", BACKGROUND), ("SidebarTab", SIDEBAR)):
        element = "ssh." + name
        style.element_create(
            element, "image", underline(ground, ground, 0),
            ("disabled", underline(ground, ground, 0)),
            ("focus selected", tile(px(4), (ground, ACCENT), ground, size=(64, 32))),
            ("selected", underline(ground, ACCENT, line)),
            ("focus", tile(px(4), (ground, ACCENT), ground, size=(64, 32))),
            ("active", underline(ground, EDGE, 1)),
            border=(px(4), px(4), px(4), line), padding=0, sticky="nsew",
        )
        tab_style = name + ".TButton"
        style.layout(tab_style, [
            (element, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [
                    ("Button.label", {"sticky": "nsew"}),
                ]}),
            ]}),
        ])
        style.configure(
            tab_style, font=SEMIBOLD, foreground=DIM, padding=(px(10), px(7), px(10), px(8)), anchor="center",
            background=ground,
        )
        style.map(tab_style, foreground=[("disabled", FAINT), ("selected", TEXT), ("active", SECONDARY)])
    style.configure("TerminalTab.TButton", padding=(px(9), px(7), px(10), px(8)))
    style.configure("SidebarTab.TButton", padding=(px(3), px(6), px(3), px(7)), font=SMALL_SEMIBOLD)
    arrow = "ssh.TabArrow"
    style.element_create(
        arrow, "image", tile(px(4), (BACKGROUND, BACKGROUND), BACKGROUND),
        ("disabled", tile(px(4), (BACKGROUND, BACKGROUND), BACKGROUND)),
        ("focus", tile(px(4), (HOVER, ACCENT), BACKGROUND)),
        ("active", tile(px(4), (HOVER, HOVER), BACKGROUND)),
        border=px(4) + 1, sticky="nsew", width=px(4) * 2 + 3, height=px(4) * 2 + 3,
    )
    style.layout("TabArrow.TButton", [
        (arrow, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]}),
        ]}),
    ])
    style.configure("TabArrow.TButton", font=HEADING_FONT, foreground=MUTED, padding=(px(6), 0), background=BACKGROUND)
    style.map("TabArrow.TButton", foreground=[("disabled", FAINT), ("active", TEXT)])

    # Lists and tables.
    row_height = max(px(ROW_HEIGHT), line_height + px(8))
    style.configure(
        "Treeview", background=WELL, fieldbackground=WELL, foreground=TEXT, rowheight=row_height, borderwidth=0,
        relief="flat", bordercolor=WELL, lightcolor=WELL, darkcolor=WELL, font=FONT, indent=px(14),
    )
    style.map(
        "Treeview", foreground=[("disabled", FAINT), ("selected", SELECT_TEXT)],
        background=[("selected", "focus", SELECTED), ("selected", SELECTED_INACTIVE)],
    )
    style.configure(
        "Treeview.Heading", background=SURFACE, foreground=DIM, font=SMALL_SEMIBOLD,
        relief="flat", bordercolor=SEPARATOR, lightcolor=SURFACE, darkcolor=SEPARATOR,
        padding=(px(8), px(6)),
    )
    style.map("Treeview.Heading", background=[("active", ELEVATED)], foreground=[("active", TEXT)])
    style.configure("Treeview.Item", padding=(px(2), 0))
    style.configure("Guide.Treeview", background=SIDEBAR, fieldbackground=SIDEBAR, foreground=SECONDARY,
                    bordercolor=SIDEBAR, lightcolor=SIDEBAR, darkcolor=SIDEBAR, rowheight=max(row_height, px(30)))
    style.map("Guide.Treeview", background=[("selected", SELECTED)], foreground=[("selected", ACCENT_TEXT)])

    for name, trough in (("", WELL), ("Sidebar.", SIDEBAR), ("Page.", BACKGROUND), ("Surface.", SURFACE)):
        for axis, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
            scrollbar = f"{name}{axis}.TScrollbar"
            style.configure(
                scrollbar, background="#2d333b", troughcolor=trough, bordercolor=trough,
                lightcolor="#2d333b", darkcolor="#2d333b", arrowcolor=MUTED, arrowsize=px(8), gripcount=0, borderwidth=0,
            )
            style.layout(scrollbar, [
                (f"{axis}.Scrollbar.trough", {"sticky": sticky, "children": [
                    (f"{axis}.Scrollbar.thumb", {"sticky": "nswe", "expand": 1}),
                ]}),
            ])
            style.map(
                scrollbar, background=[("pressed", "#545d68"), ("active", "#444c56")],
                lightcolor=[("pressed", "#545d68"), ("active", "#444c56")],
                darkcolor=[("pressed", "#545d68"), ("active", "#444c56")],
            )

    # Form controls.
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(
            name, fieldbackground=WELL, foreground=TEXT, insertcolor=TEXT, selectbackground=SELECTED,
            selectforeground=SELECT_TEXT, arrowcolor=MUTED, background=WELL, bordercolor=EDGE,
            lightcolor=WELL, darkcolor=WELL, padding=(px(8), px(5)), relief="flat", arrowsize=px(12),
        )
        style.map(
            name, fieldbackground=[("disabled", SURFACE), ("readonly", WELL)],
            foreground=[("disabled", FAINT)],
            bordercolor=[("focus", ACCENT), ("hover", EDGE_HOVER)],
            lightcolor=[("focus", WELL)], darkcolor=[("focus", WELL)],
            background=[("readonly", WELL), ("active", WELL)], arrowcolor=[("disabled", FAINT), ("active", TEXT)],
        )
    style.map("TEntry", foreground=[("readonly", MUTED), ("disabled", FAINT)])
    # The length stepper uses full-size buttons alongside a keyboard-editable field.
    style.layout("Length.TSpinbox", [
        ("Entry.field", {"sticky": "nswe", "children": [
            ("Spinbox.padding", {"sticky": "nswe", "children": [
                ("Spinbox.textarea", {"sticky": "nswe"}),
            ]}),
        ]}),
    ])
    style.configure("Length.TSpinbox", padding=(px(6), px(6)))
    style.configure("Step.TButton", padding=(px(8), px(6)), font=HEADING_FONT)
    # A field whose value cannot be saved: red border until it is fixed.
    style.configure("Invalid.TEntry", bordercolor=ERROR)
    style.map("Invalid.TEntry", bordercolor=[("focus", ERROR), ("hover", ERROR)],
              foreground=[("readonly", MUTED), ("disabled", FAINT)])
    style.configure("Placeholder.TLabel", background=WELL, foreground=FAINT, font=FONT)
    style.configure("FieldError.TLabel", background=SURFACE, foreground=ERROR_TEXT, font=SMALL_FONT)
    style.configure("DialogSection.TLabel", background=SURFACE, foreground=DIM, font=CAPTION)
    style.configure("DialogName.TLabel", background=SURFACE, foreground=TEXT, font=HEADING_FONT)
    style.configure("Category.TCombobox", font=SMALL_FONT, padding=(px(6), px(2)), fieldbackground=SIDEBAR)
    style.map("Category.TCombobox", fieldbackground=[("readonly", SIDEBAR)])
    # Replace the boxed combobox arrow with a plain chevron inside the field.
    icons = icon_set(root)
    style.element_create(
        "ssh.Combobox.arrow", "image", icons.get("chevron_down", MUTED, size=px(14)),
        ("disabled", icons.get("chevron_down", FAINT, size=px(14))),
        ("active", icons.get("chevron_down", TEXT, size=px(14))),
        sticky="", padding=(px(4), 0, px(8), 0),
    )

    # The arrow sits inside the field, so it shares the field's background and border
    # instead of standing on the widget's own (darker) background outside the frame.
    # Entry.field draws all four edges; clam's Combobox.field leaves the right edge to the arrow
    # button it normally has, so with only a chevron the border looked cut off.
    style.layout("TCombobox", [
        ("Entry.field", {"sticky": "nswe", "children": [
            ("ssh.Combobox.arrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
                ("Combobox.textarea", {"sticky": "nswe"}),
            ]}),
        ]}),
    ])
    style.configure(
        "TCheckbutton", background=SURFACE, foreground=TEXT, indicatorbackground=WELL, indicatorforeground=ACCENT_TEXT,
        upperbordercolor=EDGE, lowerbordercolor=EDGE, indicatormargin=(0, 0, px(8), 0), padding=(0, px(2)),
        focuscolor=ACCENT,
    )
    # Use the same check marks as the server assignment tree.
    def mark(checked, color):
        return icons.get("box_checked" if checked else "box", color, second=ON_ACCENT,
                         size=px(18), pad=(0, px(6)))

    style.element_create(
        "ssh.Checkbutton.indicator", "image", mark(False, DIM),
        ("disabled", "selected", mark(True, FAINT)), ("disabled", mark(False, EDGE_HOVER)),
        ("selected", "active", mark(True, ACCENT_HOVER)), ("selected", mark(True, ACCENT)),
        ("focus", mark(False, ACCENT_TEXT)), ("active", mark(False, SECONDARY)), sticky="",
    )
    style.layout("TCheckbutton", [
        ("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("ssh.Checkbutton.indicator", {"side": "left", "sticky": "w"}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                ("Checkbutton.label", {"sticky": "nswe"}),
            ]}),
        ]}),
    ])
    style.configure("Page.TCheckbutton", background=BACKGROUND, foreground=SECONDARY, font=SMALL_FONT)
    style.configure("Terminal.TCheckbutton", background=TERMINAL_BACKGROUND, foreground="#d8dee9", font=SMALL_FONT)
    style.map("Terminal.TCheckbutton", background=[("active", TERMINAL_BACKGROUND)])
    style.configure("Results.TPanedwindow", background=BACKGROUND)
    style.map("Page.TCheckbutton", background=[("active", BACKGROUND)],
              foreground=[("disabled", FAINT), ("active", TEXT)])
    style.map("TCheckbutton", background=[("active", SURFACE)], foreground=[("disabled", FAINT)])
    style.configure(
        "TRadiobutton", background=SURFACE, foreground=TEXT, indicatorbackground=WELL, indicatorforeground=ACCENT_TEXT,
        upperbordercolor=EDGE, lowerbordercolor=EDGE, indicatormargin=(0, 0, px(8), 0), padding=(0, px(2)),
        focuscolor=ACCENT,
    )
    style.map(
        "TRadiobutton", background=[("active", SURFACE)], foreground=[("disabled", FAINT)],
        indicatorbackground=[("disabled", SURFACE), ("pressed", HOVER)],
        upperbordercolor=[("focus", ACCENT), ("active", EDGE_HOVER)],
        lowerbordercolor=[("focus", ACCENT), ("active", EDGE_HOVER)],
    )

    # Sidebar.
    style.configure("Sidebar.TFrame", background=SIDEBAR)
    style.configure("Nav.TLabel", background=SIDEBAR, foreground=DIM, font=CAPTION)
    style.configure("SidebarHint.TLabel", background=SIDEBAR, foreground=DIM, font=SMALL_FONT)
    for name in ("Server", "Books"):
        style.configure(
            f"{name}.Treeview", background=SIDEBAR, fieldbackground=SIDEBAR, bordercolor=SIDEBAR,
            lightcolor=SIDEBAR, darkcolor=SIDEBAR, rowheight=row_height, font=FONT,
        )
    style.configure("Server.Treeview", indent=px(12))
    style.configure("Search.TLabel", background=WELL, foreground=DIM, font=FONT)
    style.configure(
        "Search.TEntry", padding=(0, px(4)), borderwidth=0, bordercolor=WELL, fieldbackground=WELL,
        lightcolor=WELL, darkcolor=WELL,
    )
    style.map("Search.TEntry", bordercolor=[("focus", WELL), ("hover", WELL)])

    # Workspace header and content.
    style.configure("Heading.TLabel", background=BACKGROUND, foreground=TEXT, font=HEADING_FONT)
    style.configure("Title.TLabel", background=BACKGROUND, foreground=TEXT, font=TITLE_FONT)
    style.configure("TitleEmpty.TLabel", background=BACKGROUND, foreground=MUTED, font=TITLE_FONT)
    style.configure("Eyebrow.TLabel", background=BACKGROUND, foreground=DIM, font=CAPTION)
    style.configure("Context.TLabel", background=BACKGROUND, foreground=MUTED, font=SMALL_FONT)
    style.configure("Description.TLabel", background=BACKGROUND, foreground=DIM, font=SMALL_FONT)
    style.configure("ContextStrong.TLabel", background=BACKGROUND, foreground=SECONDARY, font=SMALL_SEMIBOLD)
    style.configure("ContextWarn.TLabel", background=BACKGROUND, foreground=WARNING, font=SMALL_FONT)
    style.configure("PageIcon.TLabel", background=BACKGROUND)
    style.configure("PageField.TLabel", background=BACKGROUND, foreground=MUTED, font=SMALL_SEMIBOLD)
    style.configure("Path.TLabel", background=BACKGROUND, foreground=MUTED, font=SMALL_FONT)
    style.configure("Empty.TLabel", background=BACKGROUND, foreground=MUTED, font=FONT)
    style.configure("Chip.TLabel", foreground=DIM, font=SMALL_FONT, background=BACKGROUND)
    style.configure("BusyChip.TLabel", foreground=CONNECTING, font=SMALL_SEMIBOLD, background=BACKGROUND)
    style.configure("CardCode.TFrame", background=WELL)
    style.configure("CardCode.TLabel", background=WELL, foreground=DIM, font=SMALL_FONT)
    style.configure("CodeCaption.TLabel", background=WELL, foreground=FAINT, font=CAPTION)
    style.configure("Card.TLabel", background=SURFACE, foreground=TEXT)
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED, font=SMALL_FONT)
    style.configure("CardField.TLabel", background=SURFACE, foreground=DIM, font=CAPTION)
    style.configure("CardSummary.TLabel", background=SURFACE, foreground=MUTED, font=SMALL_SEMIBOLD)
    for name, background, tone in (("Passed", SURFACE, TEXT), ("Failed", ERROR_TINT, ERROR_TEXT)):
        style.configure(f"{name}.TFrame", background=background)
        style.configure(f"{name}.TLabel", background=background, foreground=tone, font=SMALL_SEMIBOLD)
        style.configure(f"{name}Output.TLabel", background=background, foreground=SECONDARY, font=SMALL_MONO)
        style.configure(f"{name}Address.TLabel", background=background, foreground=DIM, font=SMALL_MONO)
        style.configure(f"{name}Meta.TLabel", background=background, foreground=DIM, font=SMALL_FONT)
        style.configure(f"{name}Icon.TLabel", background=background)
    native_window(root)


def make_mark(root):
    mark = rounded_tile(root, 28, 8, "#0f2a21", "#17402f", SIDEBAR)
    for bounds in ((7, 8, 21, 9), (7, 19, 21, 20), (7, 9, 8, 19), (20, 9, 21, 19),
                   (10, 11, 11, 12), (11, 12, 12, 13), (12, 13, 13, 14), (11, 14, 12, 15),
                   (10, 15, 11, 16), (14, 15, 18, 16)):
        mark.put(ACCENT_TEXT, to=bounds)
    return mark


def make_book_icons(root):
    """Workbook list icons: True is a book in the test suite, False is not."""
    icons = icon_set(root)
    gap = (0, max(6, round(6 * icons.scale)))
    return {
        False: icons.get("book", DIM, pad=gap),
        True: icons.get("book", MUTED, badge="dot", badge_color=ACCENT_TEXT, pad=gap),
    }


def make_copy_icon(root):
    return icon_set(root).get("copy", TEXT)


def sidebar_icons(root):
    icons = icon_set(root)
    return {
        "add": icons.get("add", MUTED),
        "folder": icons.get("folder_add", MUTED),
        "file": icons.get("import", MUTED),
        "book": icons.get("folder_open", MUTED),
        "cog": icons.get("cog", MUTED),
        "help": icons.get("help", SECONDARY, size=px(19)),
        "search": icons.get("search", DIM),
        "close": icons.get("close", MUTED),
        "ctrl": icons.get("ctrl", DIM, size=px(13)),
    }
