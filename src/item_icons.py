"""User-chosen icons and colours for servers, folders, workbooks and quick actions.

Servers, folders and workbooks are stored in settings.json ("item_icons"); quick actions keep
their icon in quick_actions.json. An item without a choice uses the app's standard icon.
"""
from __future__ import annotations

import re
from struct import error as struct_error
from zlib import error as zlib_error
import tkinter as tk
from tkinter import filedialog, ttk

from i18n import tr
import dialogs
import raster
from icons import _png as raster_png, icon_set, is_picture, user_icon_dir
from ssh_core import read_json
from theme import ACCENT, HOVER, MUTED, SELECTED, SURFACE, center_window, native_window, px
from ui_actions import Tooltip, context_menu, popup_menu

# Icons offered in the picker, in display order, with Swedish names for tooltips.
CHOICES = {
    "server": "Server", "database": "Databas", "globe": "Webb", "cloud": "Moln", "terminal": "Terminal",
    "monitor": "Skärm", "cpu": "Processor", "network": "Nätverk", "shield": "Säkerhet", "lock": "Lås",
    "key": "Nyckel", "package": "Paket", "layers": "Lager", "folder": "Mapp", "building": "Kund", "home": "Hem",
    "user": "Användare", "mail": "E-post", "chart": "Statistik", "bell": "Larm", "bolt": "Snabb", "wrench": "Underhåll",
    "flag": "Flagga", "star": "Stjärna", "heart": "Favorit", "book": "Arbetsbok",
    "router": "Router", "wifi": "Trådlöst", "harddrive": "Hårddisk", "archive": "Arkiv", "calendar": "Kalender",
    "clock": "Schema", "tag": "Etikett", "bookmark": "Bokmärke", "cog": "Inställningar", "code": "Kod", "bug": "Fel",
    "rocket": "Driftsättning", "link": "Länk", "pin": "Plats", "factory": "Fabrik", "truck": "Transport",
    "lightbulb": "Idé", "eye": "Övervakning", "fire": "Brand", "printer": "Skrivare", "phone": "Telefon",
    "plug": "Ström",
}
COLORS = {
    "": ("Standard", MUTED), "teal": ("Grön", "#3ddc97"), "blue": ("Blå", "#6cb6ff"),
    "violet": ("Lila", "#c69ff5"), "yellow": ("Gul", "#e3b341"), "orange": ("Orange", "#f69d50"),
    "red": ("Röd", "#ff8c84"), "pink": ("Rosa", "#f778ba"), "gray": ("Grå", "#7d8590"),
}


# Set by the app: how many items use an own picture, and how to clear it from them when it is deleted.
picture_users = lambda _name: 0  # noqa: E731
forget_picture = lambda _name: None  # noqa: E731
picture_changed = lambda _name: None  # noqa: E731

USER_FILE = re.compile(r"file:[0-9a-f]{12}\.png")


def color_value(name, default):
    return COLORS[name][1] if name in COLORS and name else default


def valid_icon(name):
    """A drawn icon or an imported image ("file:<hash>.png")."""
    if not isinstance(name, str):
        return False
    return name in CHOICES or bool(USER_FILE.fullmatch(name))


def icon_label(name):
    return tr("Egen bild") if name.startswith("file:") else tr(CHOICES[name]) if name in CHOICES else name


def user_images():
    """Images imported earlier, newest first, so they can be reused on other items."""
    try:
        files = [path for path in user_icon_dir().glob("*.png") if USER_FILE.fullmatch("file:" + path.name)]
    except OSError:
        return []
    return ["file:" + path.name for path in sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)]


def load_item_icons(path):
    """Map ("server", id) / ("folder", anchor, path) / ("book", path) -> (icon, colour)."""
    try:
        data = read_json(path).get("item_icons", []) if path.is_file() else []
    except (OSError, ValueError, AttributeError):
        return {}
    result = {}
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or not valid_icon(entry.get("icon")):
            continue
        color = entry.get("color", "") if entry.get("color", "") in COLORS else ""
        if isinstance(entry.get("server"), str):
            result[("server", entry["server"])] = (entry["icon"], color)
        elif isinstance(entry.get("book"), str):
            result[("book", entry["book"])] = (entry["icon"], color)
        elif isinstance(entry.get("folder"), list) and len(entry["folder"]) == 2:
            result[("folder", entry["folder"][0], entry["folder"][1])] = (entry["icon"], color)
    return result


def dump_item_icons(item_icons):
    records = []
    for key, (icon, color) in item_icons.items():
        record = {"server": key[1]} if key[0] == "server" else {"book": key[1]} if key[0] == "book" else {
            "folder": [key[1], key[2]]}
        records.append({**record, "icon": icon, "color": color})
    return records


class IconField(ttk.Frame):
    """The "Ikon" row of an edit dialog: shows the item's icon and opens the picker.

    ``value`` is None while unchanged, (icon, colour) after a choice, or ("", "") to go back
    to the standard icon. The caller applies it when the dialog is saved.
    """

    def __init__(self, parent, what, current, default_icon):
        super().__init__(parent)
        self.what = what
        self.current = current
        self.default_icon = default_icon
        self.value = None
        self.icons = icon_set(parent._root())
        self.button = ttk.Button(self, command=self.choose, compound="left", style="TButton")
        self.button.pack(side="left")
        Tooltip(self.button, tr("Välj en egen ikon och färg."))
        self.show(current)

    def show(self, choice):
        icon, color = choice if choice and choice[0] else (self.default_icon, "")
        label = icon_label(icon) if choice and choice[0] else tr("Standard")
        self.button.configure(image=self.icons.get(icon, color_value(color, MUTED)), text=tr("  {0}  ·  Byt…", label))

    def choose(self):
        dialog = self.winfo_toplevel()
        effective = self.value if self.value is not None else self.current
        choice = ask_icon(dialog, self.what, effective if effective and effective[0] else None, self.default_icon)
        # A picture deleted in the picker can no longer be this item's icon.
        if self.value and missing_picture(self.value[0]):
            self.value = ("", "")
        if self.current and missing_picture(self.current[0]):
            self.current = None
        if choice is None:
            self.show(self.value if self.value is not None else self.current)
        # The picker took over the modal grab; give it back to the edit dialog.
        if dialog.winfo_exists():
            dialog.grab_set()
            dialog.focus_set()
        if choice is not None:
            self.value = choice
            self.show(choice)


def missing_picture(name):
    return name.startswith("file:") and not (user_icon_dir() / name[5:]).is_file()


def ask_icon(parent, what, current, default_icon):
    """Themed picker. Returns (icon, colour), ("", "") to go back to the standard icon, or None on cancel."""
    owner = parent.winfo_toplevel()
    icons = icon_set(owner._root())
    dialog = tk.Toplevel(owner, background=SURFACE)
    native_window(dialog)
    dialog.withdraw()
    dialog.title(tr("Välj ikon"))
    dialog.transient(owner)
    dialog.resizable(False, False)
    chosen_icon, chosen_color = current or (default_icon, "")
    state = {"icon": chosen_icon, "color": chosen_color}
    result = []

    page = ttk.Frame(dialog, padding=px(20))
    page.pack(fill="both", expand=True)
    head = ttk.Frame(page)
    head.pack(fill="x")
    preview = ttk.Label(head)
    preview.pack(side="left", padx=(0, px(12)))
    titles = ttk.Frame(head)
    titles.pack(side="left", fill="x")
    ttk.Label(titles, text=tr("Välj ikon"), style="DialogTitle.TLabel").pack(anchor="w")
    ttk.Label(titles, text=what, style="Hint.TLabel").pack(anchor="w")

    sections = ttk.Frame(page)
    sections.pack(fill="x", pady=(px(14), px(10)))
    cells = {}
    swatches = {}
    color_widgets = []

    def paint():
        color = color_value(state["color"], MUTED)
        preview.configure(image=icons.get(state["icon"], color, size=px(32)))
        for name, cell in cells.items():
            selected = name == state["icon"]
            cell.configure(image=icons.get(name, color if selected else MUTED, size=px(20)),
                           background=SELECTED if selected else SURFACE,
                           highlightbackground=ACCENT if selected else SURFACE)
        for name, swatch in swatches.items():
            swatch.configure(highlightbackground=ACCENT if name == state["color"] else SURFACE)
        # Pictures keep their own colours, so the colour row only applies to drawn icons.
        for widget in color_widgets:
            widget.configure(state="disabled" if is_picture(state["icon"]) else "normal")

    def pick(name):
        state["icon"] = name
        paint()

    def add_cells(grid, names, start=0):
        for index, name in enumerate(names, start):
            cell = tk.Label(grid, background=SURFACE, width=px(34), height=px(34), highlightthickness=1,
                            highlightbackground=SURFACE, cursor="hand2", takefocus=1)
            cell.grid(row=index // 9, column=index % 9, padx=px(2), pady=px(2))
            cell.bind("<Button-1>", lambda _event, name=name: pick(name))
            cell.bind("<space>", lambda _event, name=name: pick(name))
            cell.bind("<Enter>", lambda _event, cell=cell, name=name: cell.configure(background=HOVER)
                      if name != state["icon"] else None)
            cell.bind("<Leave>", lambda _event: paint())
            Tooltip(cell, icon_label(name) + (tr("\nHögerklicka för att ta bort bilden.") if is_picture(name) else ""))
            if is_picture(name):
                cell.bind("<Button-3>", lambda event, name=name: picture_menu(event, name))
            cells[name] = cell

    def picture_menu(event, name):
        menu = context_menu(dialog)
        try:
            solid = raster.solid_background(*raster.trim(*raster.decode(user_icon_dir() / name[5:]))) is not None
        except (OSError, ValueError, struct_error, IndexError, zlib_error):
            solid = False
        menu.add_command(label=tr("Gör bakgrunden genomskinlig"), command=lambda: clear_background(name), icon="icon",
                         state="normal" if solid else "disabled")
        menu.add_command(label=tr("Ta bort bilden…"), command=lambda: delete_picture(name), icon="remove")
        return popup_menu(menu, event.x_root, event.y_root)

    def clear_background(name):
        """Make a saved picture's one-coloured background transparent, in place (items keep using it)."""
        path = user_icon_dir() / name[5:]
        try:
            width, height, rows = raster.decode(path)
            path.write_bytes(raster_png(raster.normalise(width, height, rows, width, transparent=True)))
        except (OSError, ValueError, struct_error, IndexError, zlib_error) as error:
            dialogs.showerror(tr("Bakgrunden kunde inte tas bort"), str(error), parent=dialog)
            return
        icons.forget(name)
        picture_changed(name)
        paint()

    def ask_transparent():
        confirmed = dialogs.askyesno(
            tr("Genomskinlig bakgrund"),
            tr("Bilden har en enfärgad bakgrund. Vill du göra bakgrunden genomskinlig, så att bara motivet syns "
            "i listorna?"),
            parent=dialog,
        )
        if dialog.winfo_exists():
            dialog.grab_set()  # The question took the modal grab.
            dialog.focus_set()
        return confirmed

    def delete_picture(name):
        users = picture_users(name)
        note = tr("\n\nDen används av {0} objekt, som får sin standardikon igen.", users) if users else ""
        confirmed = dialogs.askyesno(
            tr("Ta bort egen bild"),
            tr("Ta bort bilden från appen?{0}\n\nOriginalfilen du valde påverkas inte.", note),
            parent=dialog,
        )
        if dialog.winfo_exists():
            dialog.grab_set()  # The question took the modal grab.
            dialog.focus_set()
        if not confirmed:
            return
        try:
            (user_icon_dir() / name[5:]).unlink(missing_ok=True)
        except OSError as error:
            dialogs.showerror(tr("Bilden kunde inte tas bort"), str(error), parent=dialog)
            return
        forget_picture(name)
        icons.forget(name)
        cells.pop(name).destroy()
        remaining = [cell for key, cell in cells.items() if is_picture(key)]
        for index, cell in enumerate(remaining):
            cell.grid(row=index // 9, column=index % 9)
        if not remaining:
            own_hint.grid(row=0, column=0, columnspan=9, sticky="w")
        if state["icon"] == name:
            state["icon"], state["color"] = default_icon, ""
        paint()

    def section(title):
        ttk.Label(sections, text=title, style="Field.TLabel").pack(anchor="w", pady=(px(6), px(2)))
        grid = tk.Frame(sections, background=SURFACE)
        grid.pack(anchor="w")
        return grid

    add_cells(section(tr("Ikoner")), list(CHOICES))
    own_head = ttk.Frame(sections)
    own_head.pack(fill="x", pady=(px(6), px(2)))
    ttk.Label(own_head, text=tr("Egna bilder"), style="Field.TLabel").pack(side="left")
    own_grid = tk.Frame(sections, background=SURFACE)
    own_grid.pack(anchor="w")
    own = user_images()
    if current and current[0].startswith("file:") and current[0] not in own:
        own.insert(0, current[0])
    own_hint = ttk.Label(own_grid, text=tr("Välj en bild, till exempel en logotyp (PNG, JPEG, ICO med flera)."), style="Hint.TLabel")

    def import_file():
        path = filedialog.askopenfilename(parent=dialog, title=tr("Välj en bild som ikon"),
                                          filetypes=[(tr("Bilder"), " ".join(raster.PICTURE_TYPES)), (tr("Alla filer"), "*.*")])
        if not path:
            return
        try:
            picture = raster.load_picture(path)
            transparent = raster.solid_background(*raster.trim(*picture)) is not None and ask_transparent()
            name = "file:" + raster.store(raster.normalise(*picture, transparent=transparent), user_icon_dir())
        except (OSError, ValueError, struct_error, IndexError, zlib_error) as error:
            dialogs.showerror(tr("Bilden kunde inte användas"), f"{error}", parent=dialog)
            return
        own_hint.grid_remove()
        if name not in cells:
            add_cells(own_grid, [name], sum(cell.startswith("file:") for cell in cells))
        pick(name)

    ttk.Button(own_head, text=tr("Egen bild…"), command=import_file).pack(side="right")
    if own:
        add_cells(own_grid, own)
    else:
        own_hint.grid(row=0, column=0, columnspan=9, sticky="w")

    color_title = ttk.Label(page, text=tr("Färg (gäller ritade ikoner)"), style="Field.TLabel")
    color_title.pack(anchor="w")
    color_widgets.append(color_title)
    colors = tk.Frame(page, background=SURFACE)
    colors.pack(anchor="w", pady=(px(4), 0))
    for name, (label, value) in COLORS.items():
        swatch = tk.Label(colors, background=SURFACE, highlightthickness=2, highlightbackground=SURFACE,
                          image=icons.get("status_dot" if name else "status_ring", value, size=px(22)),
                          cursor="hand2", takefocus=1)
        swatch.pack(side="left", padx=(0, px(4)))
        swatch.bind("<Button-1>", lambda _event, name=name: None if is_picture(state["icon"]) else (
            state.update(color=name), paint()))
        color_widgets.append(swatch)
        Tooltip(swatch, tr(label))
        swatches[name] = swatch

    footer = ttk.Frame(page)
    footer.pack(fill="x", pady=(px(18), 0))

    def accept(_event=None):
        result.append((state["icon"], "" if is_picture(state["icon"]) else state["color"]))
        dialog.destroy()

    def standard():
        result.append(("", ""))
        dialog.destroy()

    ttk.Button(footer, text=tr("Standardikon"), command=standard).pack(side="left")
    ttk.Button(footer, text="OK", style="Primary.TButton", command=accept).pack(side="right")
    ttk.Button(footer, text=tr("Avbryt"), command=dialog.destroy).pack(side="right", padx=(0, px(6)))
    dialog.bind("<Return>", accept)
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    paint()
    center_window(dialog, owner)
    dialog.grab_set()
    dialog.focus_set()
    dialog.wait_window()
    return result[0] if result else None
