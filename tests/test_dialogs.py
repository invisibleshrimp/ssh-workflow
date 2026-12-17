"""Themed question and error dialogs: Enter means yes, Esc or closing the window means no."""
import importlib
import os
import tkinter as tk

from fixture import Results, make_sandbox, start_app

import dialogs

results = Results("dialogs")
root, app = start_app(make_sandbox("dialogs"), visible=True, geometry="1000x640+40+40")
# The fixture replaces the dialogs with stubs; this test needs the real ones.
dialogs = importlib.reload(dialogs)
shots = os.environ.get("DIALOG_SHOTS")


def answer(action, shot=None):
    """Run ``action`` on the dialog that opens next, after it is drawn."""
    def act():
        dialog = [widget for widget in root.winfo_children() if isinstance(widget, tk.Toplevel)][-1]
        dialog.update()
        if shot and shots:
            from PIL import ImageGrab

            x, y = dialog.winfo_rootx(), dialog.winfo_rooty()
            ImageGrab.grab(bbox=(x, y, x + dialog.winfo_width(), y + dialog.winfo_height()),
                           all_screens=True).save(os.path.join(shots, shot))
        action(dialog)
    root.after(400, act)


answer(lambda dialog: dialog.event_generate("<Return>"), "dialog_confirm.png")
results.check("Enter answers Ja", dialogs.askyesno(
    "Bekräfta SSH-körning",
    "Kör 2 cellkörningar från 1 arbetsböcker mot följande servrar?\n\ndemo-database\ndemo-node-primary",
    parent=root) is True)
answer(lambda dialog: dialog.event_generate("<Escape>"))
results.check("Esc answers Nej", dialogs.askyesno("Ta bort", "Ta bort mappen?", parent=root) is False)
answer(lambda dialog: dialog.destroy())
results.check("closing the window answers Nej", dialogs.askyesno("Ta bort", "Ta bort mappen?", parent=root) is False)
answer(lambda dialog: dialog.event_generate("<Return>"), "dialog_error.png")
results.check("error dialog closes with OK", dialogs.showerror(
    "Kunde inte spara profilen", "Profilnamnet finns redan.", parent=root) is None)

# Every dialog opens in the middle of the app window, also when the app has moved.
def centred(dialog):
    root.update()
    dialog.update()
    app_x = root.winfo_rootx() + root.winfo_width() / 2
    app_y = root.winfo_rooty() + root.winfo_height() / 2
    x = dialog.winfo_rootx() + dialog.winfo_width() / 2
    y = dialog.winfo_rooty() + dialog.winfo_height() / 2
    return abs(x - app_x) <= 4 and abs(y - app_y) <= 4, (round(x), round(y), round(app_x), round(app_y))


def newest():
    root.update()
    found = []

    def walk(widget):
        for child in widget.winfo_children():
            if isinstance(child, tk.Toplevel) and child.winfo_viewable():
                found.append(child)
            walk(child)

    walk(root)
    return found[-1]


positions = []


def check_and_close(dialog):
    try:
        positions.append(centred(dialog))
    except Exception as error:  # Report instead of leaving the dialog open.
        positions.append((False, repr(error)))
    dialog.event_generate("<Escape>")


answer(check_and_close)
dialogs.askyesno("Ta bort", "Ta bort mappen?", parent=root)
results.check("question centred", positions and positions[0][0], positions)
root.geometry("900x600+160+90")
root.update()
for name, open_dialog in (
    ("server", lambda: app.edit_host(app.hosts["demo-database"])),
    ("folder", lambda: app.edit_folder(("", "Exempel"))),
    ("password", lambda: (app.host_list.selection_set(("demo-database",)), app.edit_password())),
    ("workbook", lambda: app.edit_book(new=True)),
    ("quick action", app.new_quick_action),
):
    open_dialog()
    dialog = newest()
    ok, detail = centred(dialog)
    results.check(f"{name} dialog centred on the moved app", ok, detail)
    results.check(f"{name} dialog is modal", dialog.grab_current() is not None)
    dialog.destroy()
    root.update()

import app as app_module  # noqa: E402

results.check("app reports errors with the themed dialog", app_module.dialogs is dialogs)
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
