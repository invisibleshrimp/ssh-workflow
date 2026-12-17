"""Terminal settings: chosen from the tab's right-click menu, used by every terminal, kept between starts."""
import json
import threading

from fixture import Results, make_sandbox, pump, start_app

import app as app_module  # noqa: E402 - the fixture puts src on the path
import dialogs  # noqa: E402
import terminal_pane  # noqa: E402
import terminal_settings  # noqa: E402
from terminal_settings import TerminalSettings, TerminalSettingsDialog  # noqa: E402

results = Results("terminal_settings")
settings_path = make_sandbox("terminal_settings")
stored = settings_path.with_name("terminal.json")

# Saved file: read back as written; a damaged file or odd values fall back to the defaults.
terminal_settings.save(stored, TerminalSettings(family="Consolas", size=14, scheme="Dracula"))
results.check("settings read back", terminal_settings.load(stored) == TerminalSettings(
    family="Consolas", size=14, scheme="Dracula"))
stored.write_text("{not json", encoding="utf-8")
results.check("damaged file gives the defaults", terminal_settings.load(stored) == TerminalSettings())
stored.write_text(json.dumps({"size": 99, "scheme": "Okänt", "cursor": "x", "copy_on_select": "ja"}), encoding="utf-8")
loaded = terminal_settings.load(stored)
results.check("odd values are corrected", loaded.size == 24 and loaded.scheme == "Nord" and loaded.cursor == "block"
              and loaded.copy_on_select is True, loaded)
stored.unlink()

root, app = start_app(settings_path, visible=True, geometry="1100x700+40+40")
root.attributes("-topmost", True)
results.check("defaults without a file", app.terminal_settings == TerminalSettings())


def open_pane(number):
    pane = terminal_pane.TerminalPane(
        app.tabs, app.ssh, lambda *_: None, number, "demo-database", threading.Lock(), on_disconnect=lambda _pane: None,
        on_settings=app.edit_terminal_settings,
    )
    app.terminals.append(pane)
    app.tabs.add(pane, text=pane.tab_title)
    app.tabs.select(pane)
    pump(root, 0.3)
    return pane


first, second = open_pane(1), open_pane(2)

# Right-clicking a terminal tab offers the settings.
menus = []
original_popup = app_module.popup_menu
app_module.popup_menu = lambda menu, *_position: menus.append([entry.label for entry in menu.entries if entry])
try:
    button = app.tabs.buttons[str(first)]
    button.event_generate("<Button-3>", x=5, y=5)
    pump(root)
finally:
    app_module.popup_menu = original_popup
results.check("tab menu has Terminalinställningar", menus and menus[-1][0] == "Terminalinställningar…", menus)
results.check("tab menu can detach and disconnect", menus and {"Lossa till eget fönster", "Koppla från"} <= set(menus[-1]))
results.check("the terminal's own menu has the settings too", any(
    entry and entry.label == "Terminalinställningar…" for entry in first.popup.entries))

# The dialog: choose a font, size, colours and behaviour, then save.
dialog = TerminalSettingsDialog(root, app.terminal_settings, app.save_terminal_settings)
pump(root)
results.check("dialog offers installed fonts", "Consolas" in dialog.family.cget("values"), dialog.family.cget("values"))
results.check("dialog offers colour schemes", set(dialog.scheme.cget("values")) == set(terminal_settings.SCHEMES))
results.check("dialog is modal", dialog.window.grab_current() is not None)
dialog.family.set("Consolas")
dialog.size.set("15")
dialog.scheme.set("Klassisk mörk")
dialog.cursor.set("Understruken")
dialog.spacing.set("Luftigt")
dialog.scrollback.set("10000 rader")
dialog.right_click_paste.set(False)
dialog.copy_on_select.set(False)
dialog.confirm_paste.set(False)
dialog.update_preview()
results.check("preview follows the choices", dialog.preview.cget("background") == "#0c0c0c"
              and dialog.preview_font.actual("size") == 15)
dialog.save()
pump(root, 0.3)

saved = json.loads(stored.read_text(encoding="utf-8"))
results.check("saved to terminal.json", saved["family"] == "Consolas" and saved["size"] == 15
              and saved["scheme"] == "Klassisk mörk" and saved["scrollback"] == 10000, saved)
for name, pane in (("first", first), ("second", second)):
    results.check(f"{name} terminal uses the new font", pane.font.actual("family") == "Consolas"
                  and pane.font.actual("size") == 15, pane.font.actual())
    results.check(f"{name} terminal uses the new colours", pane.display.cget("background") == "#0c0c0c")
results.check("underlined cursor", str(first.display.tag_cget("cursor", "underline")) in ("1", "true"))
results.check("longer scrollback", first.screen.history.size == 10000, first.screen.history.size)
results.check("new terminals use the settings too", open_pane(3).font.actual("size") == 15)

# Behaviour switches.
sent = []
first.send = sent.append
shown = []
original_pane_popup = terminal_pane.popup_menu
terminal_pane.popup_menu = lambda menu, *_position: shown.append(menu)
try:
    root.clipboard_clear()
    root.clipboard_append("df -h")
    first.display.event_generate("<Button-3>", x=20, y=20)
    pump(root)
finally:
    terminal_pane.popup_menu = original_pane_popup
results.check("right-click opens the menu instead of pasting", shown and not sent, (shown, sent))
app.tabs.select(first)
first.stream.feed(b"uptime\r\n")
first.render()
pump(root)
x, y, _width, height = first.display.bbox("1.0")
end_x, _, _, _ = first.display.bbox("1.6")
y += height // 2
root.clipboard_clear()
root.clipboard_append("kept")
first.display.event_generate("<Button-1>", x=x + 1, y=y)
first.display.event_generate("<B1-Motion>", x=end_x + 1, y=y)
first.display.event_generate("<ButtonRelease-1>", x=end_x + 1, y=y)
pump(root)
results.check("selecting no longer copies", root.clipboard_get() == "kept", root.clipboard_get())
first.display.event_generate("<<Copy>>")
results.check("manual copy still works", root.clipboard_get() == "uptime", root.clipboard_get())
questions = []
dialogs.askyesno = lambda *args, **_options: questions.append(args) or True
root.clipboard_clear()
root.clipboard_append("ls\npwd\n")
first.paste()
results.check("several lines paste without a question", sent == ["ls\rpwd\r"] and not questions, (sent, questions))

results.check("no errors", not app.errors, app.errors)
for pane in list(app.terminals):
    pane.destroy()
root.destroy()

# Remembered after a restart.
root, app = start_app(settings_path)
results.check("settings kept after restart", app.terminal_settings.family == "Consolas"
              and app.terminal_settings.size == 15 and not app.terminal_settings.right_click_paste, app.terminal_settings)
root.destroy()
results.finish()
