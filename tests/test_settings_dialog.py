"""Settings categories, Windows backdrop, and language persistence."""
import json
import sys
from tkinter import Toplevel, ttk
from unittest.mock import patch

from PIL import Image

from fixture import Results, make_sandbox, pump, start_app
from run_history import history_status
from ui_actions import MenuCombobox


def widgets(parent, widget_type):
    for child in parent.winfo_children():
        if isinstance(child, widget_type):
            yield child
        yield from widgets(child, widget_type)


def open_settings(app):
    app.settings_button.invoke()
    pump(app.root)
    dialog = next(window for window in app.root.winfo_children() if isinstance(window, Toplevel))
    return dialog, {button.cget("text"): button for button in widgets(dialog, ttk.Button)}


results = Results("settings")
settings = make_sandbox("settings_dialog")
root, app = start_app(settings, visible=True)
pump(root)

def app_image(**_):
    return Image.new("RGB", (root.winfo_width(), root.winfo_height()), "#383e50")


before = set(root.winfo_children())
with patch("settings_dialog.ImageGrab.grab", side_effect=app_image) as grab:
    dialog, buttons = open_settings(app)
    if sys.platform == "win32":
        results.check("blur requests only the app window", grab.call_args.kwargs == {"window": root.winfo_id()})
overlay = set(root.winfo_children()) - before - {dialog}
if sys.platform == "win32":
    results.check("the blurred backdrop covers only the app client area", len(overlay) == 1
                  and next(iter(overlay)).winfo_manager() == "place")
results.check("existing installs open settings in Swedish", dialog.title() == "Inställningar")
lang, start = [combo for combo in widgets(dialog, MenuCombobox) if combo.winfo_ismapped()]
results.check("settings navigation is to the left of the visible content",
              buttons["Allmänt"].winfo_rootx() < lang.winfo_rootx() and not buttons["Välj WinSCP-program…"].winfo_ismapped())
results.check("settings uses cards without horizontal separators",
              lang.master.cget("style") == "Card.TFrame" and start.master.cget("style") == "Card.TFrame"
              and not list(widgets(dialog, ttk.Separator)))
lang.choose("English")
start.choose("Arbetsböcker")
next(button for button in widgets(dialog, ttk.Button)
     if button.cget("text") == "Spara" and button.winfo_ismapped()).invoke()
results.check("language and startup tab are saved under stable keys",
              {key: json.loads(app.window_file.read_text())[key] for key in ("language", "startup_sidebar_tab")}
              == {"language": "en", "startup_sidebar_tab": "books"})
buttons["Stäng"].invoke()
results.check("closing settings removes the backdrop", all(not child.winfo_exists() for child in overlay))
results.check("no Swedish UI errors", not app.errors, app.errors)
root.destroy()

root, app = start_app(settings, visible=True)
pump(root)
results.check("English activates on the next launch with the selected sidebar tab",
              app.settings_button.cget("text") == "Settings" and app.sidebar_tab == "books"
              and app.category_picker.get() == "All categories")
with patch("settings_dialog.ImageGrab.grab", side_effect=OSError):
    dialog, buttons = open_settings(app)
results.check("settings remains usable when window capture is unavailable",
              dialog.title() == "Settings" and dialog.grab_current() is dialog)
buttons["Terminal"].invoke()
root.update_idletasks()
results.check("the terminal editor is embedded in the English settings content",
              any(label.cget("text") == "Color scheme" and label.winfo_ismapped()
                  for label in widgets(dialog, ttk.Label))
              and any("Classic dark" in combo.cget("values") for combo in widgets(dialog, MenuCombobox)
                      if combo.winfo_ismapped()))
terminal_fields = [combo for combo in widgets(dialog, MenuCombobox) if combo.winfo_ismapped()]
results.check("terminal controls fit in two aligned columns",
              len(terminal_fields) == 6 and
              {combo.winfo_rootx() for combo in terminal_fields[::2]} == {terminal_fields[0].winfo_rootx()} and
              {combo.winfo_rootx() for combo in terminal_fields[1::2]} == {terminal_fields[1].winfo_rootx()} and
              terminal_fields[0].winfo_rootx() + terminal_fields[0].winfo_width() < terminal_fields[1].winfo_rootx())
buttons["Connections"].invoke()
root.update_idletasks()
results.check("switching categories shows the connection controls and hides the terminal editor",
              buttons["Choose WinSCP program…"].winfo_ismapped()
              and not buttons["Restore defaults"].winfo_ismapped())
results.check("saved result statuses display in the active language",
              history_status("Avvikelse") == "Mismatch" and history_status("Slutkod 2") == "Exit code 2")
buttons["Data and history"].invoke()
with patch("settings_dialog.os.startfile") as open_folder:
    buttons["Open data folder"].invoke()
results.check("the app data action opens the active profile folder",
              open_folder.call_args.args == (settings.parent,))
buttons["Close"].invoke()
results.check("no English UI errors", not app.errors, app.errors)
root.destroy()
results.finish()
