"""Password detection, generation preferences and quick-action integration."""
import json
import string
from dataclasses import replace
from tkinter import ttk
from unittest.mock import patch

from fixture import PRIMARY, FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle

from password_generator import MAX_LENGTH, MIN_LENGTH, SIMILAR, PasswordOptions
from theme import TEXT, WELL
from quick_actions import format_parameters, parse_parameters
from settings_dialog import SettingsDialog


results = Results("password generator")
fields = parse_parameters(
    "newPassword = New password\nsecret:password = Code\npwd:text = Working directory\n"
    "account_key = Nytt lösenord\nwhen:datetime = Date\nusername = User"
)
results.check("existing and explicit password inputs are recognized",
              [field.name for field in fields if field.is_password] == ["newPassword", "secret", "account_key"])
results.check("explicit types round-trip without changing older definitions",
              parse_parameters(format_parameters(fields)) == fields and fields[4].is_datetime)

defaults = PasswordOptions()
for _ in range(20):
    password = defaults.generate()
    if not (len(password) == 20 == len(set(password)) and not set(password).intersection(SIMILAR)
            and all(set(password).intersection(group)
                    for group in (string.ascii_uppercase, string.ascii_lowercase, string.digits))):
        raise AssertionError("a generated password violated the default options")
options = replace(defaults, length=64, symbols=True, other_symbols=True, no_duplicates=False)
password = options.generate()
results.check("the two symbol sets can be included and every selected type is represented",
              len(password) == 64 and all(set(password).intersection(group) for group in options.character_groups()))
results.check("impossible saved options fall back to valid defaults",
              PasswordOptions.from_data({"length": 128, "uppercase": False}) == defaults)
try:
    replace(defaults, lowercase=False, uppercase=False, digits=False).generate()
except ValueError:
    pass
else:
    raise AssertionError("generator accepted an empty alphabet")

settings = make_sandbox("password_generator", quick_actions=[{
    "title": "Test action",
    "source": '#@/./\nprintf "%s\\n" "$newPassword"',
    "parameters": "username = User\nnewPassword = Password\nother:password = Code",
}])
root, app = start_app(settings, visible=True)
app.show_sidebar_tab("quick_actions")
app.quick_list.selection_set("0")
app.open_quick_row()
app.quick_fields["username"].set("example-user")
app.quick_fields["other"].set("fictional-test-value")
buttons = [child for child in app.quick_form.winfo_children() if isinstance(child, ttk.Button)]
buttons[0].invoke()
generated = app.quick_fields["newPassword"].get()
entries = [child for child in app.quick_form.winfo_children() if isinstance(child, ttk.Entry)]
results.check("only password fields have generator controls and generation updates only its field",
              len(buttons) == 4 and len(generated) == 20 and app.quick_fields["username"].get() == "example-user"
              and app.quick_fields["other"].get() == "fictional-test-value")
results.check("password entries start masked and can be revealed deliberately",
              [entry.cget("show") for entry in entries] == ["", "•", "•"])
buttons[1].invoke()
results.check("the eye reveals only the associated field", entries[1].cget("show") == "" and entries[2].cget("show") == "•")

network = FakeNetwork(app.ssh, outputs={PRIMARY: (f"Echo: {generated}\r\n".encode(), 0)})
with patch("dialogs.askyesno", return_value=True) as confirm:
    app.run_quick_action()
    wait_idle(root, app)
result_text = app.output.get("1.0", "end")
results.check("confirmation and local output omit the literal password",
              generated not in confirm.call_args.args[1] and "example-user" in confirm.call_args.args[1]
              and generated not in result_text and "Echo: ••••••" in result_text)
results.check("the remote script still receives the generated value",
              any(generated in channel.command for transport in network.transports[PRIMARY] for channel in transport.channels))
history = list((settings.parent / "history").glob("*.json"))
results.check("recorded run history excludes the literal password",
              bool(history) and all(generated not in path.read_text(encoding="utf-8") for path in history))

dialog = SettingsDialog(app)
dialog.select("Lösenord")
pump(root)
page = dialog.pages["Lösenord"]
card = next(child for child in page.winfo_children() if child.cget("style") == "Card.TFrame")
length_row = card.winfo_children()[0]
length_entry = next(child for child in length_row.winfo_children() if isinstance(child, ttk.Spinbox))
style = ttk.Style(root)
name = length_entry.cget("style")
results.check("length uses readable dark input colors", style.lookup(name, "fieldbackground") == WELL
              and style.lookup(name, "foreground") == TEXT)
steps = {w.cget("text"): w for w in length_row.winfo_children() if isinstance(w, ttk.Button)}
length_entry.set(str(MIN_LENGTH))
steps["−"].invoke()
results.check("minimum disables decrease", steps["−"].instate(["disabled"]) and length_entry.get() == str(MIN_LENGTH))
steps["+"].invoke()
results.check("increment updates the editable field", length_entry.get() == str(MIN_LENGTH + 1))
length_entry.set(str(MAX_LENGTH))
results.check("maximum disables increase", steps["+"].instate(["disabled"]))
length_entry.set("10")
length_entry.focus_force()
pump(root)
length_entry.event_generate("<Up>")
results.check("keyboard stepper", length_entry.get() == "11")
length_entry.set("24")
actions = next(child for child in page.winfo_children() if any(isinstance(w, ttk.Button) for w in child.winfo_children()))
next(child for child in actions.winfo_children() if child.cget("text") == "Spara").invoke()
results.check("settings page saves options and the generator updates immediately",
              json.loads(app.window_file.read_text())["password_generator"]["length"] == 24
              and len(app.password_options.generate()) == 24)
dialog.window.destroy()
root.destroy()
root, app = start_app(settings)
results.check("preferences survive a restart and generated passwords are absent from stored settings",
              app.password_options.length == 24 and generated not in app.window_file.read_text())
root.destroy()
results.finish()
