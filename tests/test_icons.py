"""Icons chosen in the edit dialogs of servers, jump hosts, folders, workbooks and quick actions."""
import json
import os
import tkinter as tk
from tkinter import ttk

from fixture import JUMP, PRIMARY, Results, make_sandbox, pump, start_app

import icons
import item_icons
from host_tree import folder_iid
from item_icons import IconField
from ui_actions import context_menu

results = Results("icons")
quick = [{"title": "Disk", "source": "df -h", "parameters": "", "targets": [], "empty_is_no_match": False}]
settings = make_sandbox("icons", quick_actions=quick)
root, app = start_app(settings, visible=True, geometry="1150x720+30+30")
shots = os.environ.get("ICON_SHOTS")


def grab(widget, name, size=None):
    if not shots:
        return
    from PIL import ImageGrab

    widget.winfo_toplevel().attributes("-topmost", True)  # Never capture another app's window.
    widget.update()
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    w, h = size or (widget.winfo_width(), widget.winfo_height())
    ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(os.path.join(shots, name))


def newest_dialog():
    """The most recently opened window, also when it belongs to another dialog (like the icon picker)."""
    pump(root, 0.3)

    def windows(widget):
        for child in widget.winfo_children():
            if isinstance(child, tk.Toplevel):
                yield child
            yield from windows(child)

    return list(windows(root))[-1]


def find(widget, kind):
    for child in widget.winfo_children():
        if isinstance(child, kind):
            return child
        found = find(child, kind)
        if found is not None:
            return found
    return None


def press(dialog, text):
    def walk(widget):
        for child in widget.winfo_children():
            if isinstance(child, ttk.Button) and child.cget("text") == text:
                return child
            found = walk(child)
            if found is not None:
                return found
        return None
    walk(dialog).invoke()
    pump(root, 0.3)


results.check("every choice can be drawn", all(name in icons.SHAPES for name in item_icons.CHOICES))
results.check("at least 45 icons to choose from", len(item_icons.CHOICES) >= 45, len(item_icons.CHOICES))

# Server: open Redigera, use the real picker with the mouse, then Spara.
app.edit_host(app.hosts["demo-database"])
dialog = newest_dialog()
field = find(dialog, IconField)
results.check("server dialog has an icon row", field is not None)


def picker_grids(picker):
    """[drawn icons, own images, colours] in the picker."""
    found = []

    def walk(widget):
        for child in widget.winfo_children():
            if isinstance(child, tk.Frame) and not isinstance(child, ttk.Frame):
                found.append(child)
            else:
                walk(child)

    walk(picker)
    return found


def use_picker():
    picker = newest_dialog()
    frames = picker_grids(picker)
    frames[0].winfo_children()[list(item_icons.CHOICES).index("database")].event_generate("<Button-1>")
    frames[2].winfo_children()[list(item_icons.COLORS).index("blue")].event_generate("<Button-1>")
    pump(root, 0.2)
    grab(picker, "icon_picker.png")
    picker.event_generate("<Return>")


root.after(500, use_picker)
field.choose()
results.check("edit dialog is modal again after the picker", dialog.grab_current() == dialog, dialog.grab_current())
grab(dialog, "icon_server_dialog.png")
results.check("nothing saved before Spara", ("server", "demo-database") not in app.item_icons)
press(dialog, "Spara")
results.check("server icon saved with the dialog", app.item_icons.get(("server", "demo-database")) == ("database", "blue"),
              app.item_icons.get(("server", "demo-database")))

# Jump host and folder.
app.edit_host(app.hosts[JUMP])
dialog = newest_dialog()
find(dialog, IconField).value = ("shield", "teal")
press(dialog, "Spara")
results.check("jump host icon saved", app.item_icons.get(("server", JUMP)) == ("shield", "teal"))
app.edit_folder(("", "Exempel"))
dialog = newest_dialog()
find(dialog, IconField).value = ("building", "orange")
press(dialog, "Spara")
results.check("folder icon saved", app.item_icons.get(("folder", "", "Exempel")) == ("building", "orange"))

# Cancel leaves the icon alone.
app.edit_host(app.hosts[JUMP])
dialog = newest_dialog()
find(dialog, IconField).value = ("star", "red")
dialog.destroy()
pump(root)
results.check("closing without Spara changes nothing", app.item_icons.get(("server", JUMP)) == ("shield", "teal"))

# Workbook editor and quick action dialog.
short = next(book for book in app.books if book.stem == "Kort")
app.book_list.selection_set(str(short))
app.show_book()
app.edit_book()
dialog = newest_dialog()
find(dialog, IconField).value = ("star", "yellow")
press(dialog, "Spara")
results.check("workbook icon saved", app.item_icons.get(("book", str(short))) == ("star", "yellow"),
              app.item_icons.get(("book", str(short))))
app.show_sidebar_tab("quick_actions")
app.edit_quick_action(0)
dialog = newest_dialog()
find(dialog, IconField).value = ("wrench", "violet")
press(dialog, "Spara")
saved = json.loads(settings.with_name("quick_actions.json").read_text(encoding="utf-8"))
results.check("quick action icon saved", (saved[0]["icon"], saved[0]["color"]) == ("wrench", "violet"), saved[0])

# Own image: Egen bild… copies the file into the app's icon folder and selects it.
logo = settings.parent / "logo.png"
logo.write_bytes(icons._png([[(200, 30, 30, 1.0)] * 40 for _ in range(20)]))
picked = []


def pick_own():
    picker = newest_dialog()
    original = item_icons.filedialog.askopenfilename
    item_icons.filedialog.askopenfilename = lambda **_options: str(logo)
    try:
        press(picker, "Egen bild…")
    finally:
        item_icons.filedialog.askopenfilename = original
    picked.append(len(picker_grids(picker)[1].grid_slaves()))
    picker.event_generate("<Return>")


app.edit_host(app.hosts[JUMP])
dialog = newest_dialog()
root.after(500, pick_own)
find(dialog, IconField).choose()
press(dialog, "Spara")
choice = app.item_icons.get(("server", JUMP))
results.check("own image saved as file icon", choice and item_icons.USER_FILE.fullmatch(choice[0]), choice)
results.check("own image copied into the icon folder", choice and (settings.parent / "icons" / choice[0][5:]).is_file())
results.check("own image shown in the picker", picked == [1], picked)
results.check("own image listed for reuse", item_icons.user_images() == [choice[0]], item_icons.user_images())
results.check("picture choices reload", item_icons.load_item_icons(settings) == app.item_icons)
pump(root, 0.3)
results.check("tree draws the own image with a status dot",
              app.server_image(JUMP, "connected") is not None and not app.errors, app.errors)
app.show_sidebar_tab("hosts")
pump(root, 0.3)
grab(root, "icons_pictures.png", size=(300, 420))

# Right-click an own picture in the picker to delete it; items using it get their standard icon.
app.save_quick_action(app.quick_actions[0].__class__(**{**app.quick_actions[0].__dict__, "icon": choice[0],
                                                        "color": ""}), 0)
results.check("picture counted on every item that uses it", item_icons.picture_users(choice[0]) == 2,
              item_icons.picture_users(choice[0]))
menus, questions = [], []


def delete_own():
    picker = newest_dialog()
    grids = picker_grids(picker)
    cell = grids[1].grid_slaves()[0]
    original_popup, original_ask = item_icons.popup_menu, item_icons.dialogs.askyesno
    item_icons.popup_menu = lambda menu, *_position: menus.append(menu)
    item_icons.dialogs.askyesno = lambda title, message, **_options: questions.append(message) or True
    try:
        cell.event_generate("<Button-3>", x=4, y=4)
        pump(root, 0.1)
        entry = next(entry for entry in menus[-1].entries if entry and entry.label == "Ta bort bilden…")
        entry.command()
    finally:
        item_icons.popup_menu, item_icons.dialogs.askyesno = original_popup, original_ask
    pump(root, 0.2)
    menus.append(len(grids[1].grid_slaves()))  # Only the hint is left.
    menus.append(picker.grab_current() is not None)
    picker.event_generate("<Escape>")


app.edit_folder(("", "Exempel"))
dialog = newest_dialog()
root.after(500, delete_own)
find(dialog, IconField).choose()
dialog.destroy()
pump(root, 0.2)
results.check("question says how many items use it", questions and "2 objekt" in questions[0], questions)
results.check("picture file deleted", not (settings.parent / "icons" / choice[0][5:]).exists())
results.check("picture gone from the picker", menus[-2] == 1 and item_icons.user_images() == [], menus[-2:])
results.check("picker still modal after the question", menus[-1] is True)
results.check("server using it back to standard", ("server", JUMP) not in app.item_icons, app.item_icons)
saved = json.loads(settings.with_name("quick_actions.json").read_text(encoding="utf-8"))
results.check("quick action using it back to standard", saved[0]["icon"] == "", saved[0])
results.check("other icons untouched", app.item_icons.get(("folder", "", "Exempel")) == ("building", "orange"),
              app.item_icons.get(("folder", "", "Exempel")))

# A logo on white: the picker offers to make the background transparent.
from PIL import Image, ImageDraw  # noqa: E402

white = settings.parent / "white-logo.jpg"
picture = Image.new("RGB", (160, 120), (255, 255, 255))
ImageDraw.Draw(picture).ellipse((20, 20, 140, 100), fill=(20, 60, 200))
picture.save(white, quality=95)
background_questions, menu_states = [], []


def import_white():
    picker = newest_dialog()
    original_open, original_ask = item_icons.filedialog.askopenfilename, item_icons.dialogs.askyesno
    original_popup = item_icons.popup_menu
    item_icons.filedialog.askopenfilename = lambda **_options: str(white)
    item_icons.dialogs.askyesno = lambda title, message, **_options: background_questions.append(title) or True
    item_icons.popup_menu = lambda menu, *_position: menu_states.append(
        {entry.label: entry.state for entry in menu.entries if entry})
    try:
        press(picker, "Egen bild…")
        cell = picker_grids(picker)[1].grid_slaves()[0]
        cell.event_generate("<Button-3>", x=4, y=4)
        pump(root, 0.1)
    finally:
        item_icons.filedialog.askopenfilename, item_icons.dialogs.askyesno = original_open, original_ask
        item_icons.popup_menu = original_popup
    background_questions.append(picker.grab_current() is not None)
    picker.event_generate("<Return>")


app.edit_host(app.hosts[JUMP])
dialog = newest_dialog()
root.after(500, import_white)
find(dialog, IconField).choose()
press(dialog, "Spara")
choice = app.item_icons.get(("server", JUMP))
results.check("picker asks about the white background", background_questions[:1] == ["Genomskinlig bakgrund"],
              background_questions)
results.check("picker modal again after the question", background_questions[-1] is True)
stored = __import__("raster").decode(settings.parent / "icons" / choice[0][5:])[2]
results.check("saved picture has a transparent background", stored[0][0][3] == 0.0 or stored[63][0][3] == 0.0)
results.check("no second offer once transparent",
              menu_states and menu_states[-1].get("Gör bakgrunden genomskinlig") == "disabled", menu_states)

# Standard icon resets; tree shows the choices; menus no longer have a separate row.
app.edit_host(app.hosts[JUMP])
dialog = newest_dialog()
find(dialog, IconField).value = ("", "")
press(dialog, "Spara")
results.check("Standardikon removes the choice", ("server", JUMP) not in app.item_icons)
app.show_sidebar_tab("hosts")
pump(root, 0.3)
results.check("tree shows the folder's icon", app.host_list.item(folder_iid("", "Exempel"), "image")[0]
              not in (str(app.server_icons["folder"]), str(app.server_icons["folder_open"])))
menu = context_menu(app.host_list)
app.host_menu(menu, PRIMARY)
results.check("no separate Ikon… menu row", all(entry is None or entry.label != "Ikon…" for entry in menu.entries))
grab(root, "icons_sidebar.png", size=(300, 420))
results.check("choices reload", item_icons.load_item_icons(settings) == app.item_icons)
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
