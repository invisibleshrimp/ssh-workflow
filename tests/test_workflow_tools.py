"""Exercise the visual editor, the command palette and the actual review dialog using fixtures."""
from tkinter import ttk
from fixture import Results, make_sandbox, pump, start_app
from quick_actions import format_parameters, load_actions, parse_parameters
from quick_action_dialog import FieldEditor, QuickActionDialog
from run_review import review
from palette import palette, open_item
from file_tools import safe_batch_target
from form_fields import pick_date
from pathlib import Path

results = Results("workflow tools")
fields = """user = Name
day:date = Day
when:datetime = Time
role:dropdown(admin,guest) = Role
groups:multi(a,b) = Groups
enabled:checkbox = Active
age:number = Age
mail:email = Email
notes:textarea? = Notes
code:password = Code"""
parameters = parse_parameters(fields)
results.check("all types round trip", format_parameters(parameters) == fields)
for index, value in [(1, "2024-02-29"), (2, "2025-01-01 01:02:03"), (3, "guest"), (4, "a,b"),
                     (5, "0"), (6, "-2.4"), (7, "demo@example.org"), (8, "")]:
    results.check("valid " + parameters[index].kind, parameters[index].normalize(value) == value)
for index, value in [(1, "2025-02-29"), (3, "other"), (4, "a,c"), (5, "true"), (6, "1;"), (7, "@")]:
    try:
        parameters[index].normalize(value)
    except ValueError:
        continue
    raise AssertionError("invalid input accepted")
results.check("invalid batch names", all(safe_batch_target(Path("."), v) is None for v in
              ("../escape", "nul.log", "C:stream", "dir\\file", "name.", "CON", "a/b")))
settings = make_sandbox("workflow_tools", quick_actions=[{
    "title": "Example", "source": "true", "parameters": fields, "risk": "change"}])
root, app = start_app(settings, visible=True)


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def button(window, name):
    return next(b for b in widgets(window, ttk.Button) if b.cget("text") == name)


palette(app)
pump(root)
window = root.grab_current()
results.check("palette includes the action", any(tree.item(i, "text") == "Example"
              for tree in widgets(window, ttk.Treeview) for i in tree.get_children()))
tree = next(widgets(window, ttk.Treeview))
window.query_text.set("no-such-item-in-palette")
results.check("unmatched query clears results immediately", not tree.get_children() and not tree.selection())
window.query_text.set("Example Snabbåtgärd")
results.check("matching query selects the action", len(tree.get_children()) == 1
              and tree.item(tree.selection()[0], "text") == "Example")
window.destroy()
open_item(app, "quick_actions", 0)
pump(root)
results.check("open without running", len(app.quick_fields) == len(parameters) and not app.busy)
pick_date(root, app.quick_fields["day"], False)
pump(root)
button(root.grab_current(), "12").invoke()
results.check("calendar", app.quick_fields["day"].get().endswith("-12"))
QuickActionDialog(root, app.quick_actions[0], lambda a: app.save_quick_action(a, 0))
pump(root)
window = root.grab_current()
editor = next(widgets(window, FieldEditor))
editor.switch()
editor.switch()
results.check("manual and visual editor agree", editor.values() == parameters)
editor.move(1)
editor.edit(True)
pump(root)
dialog = root.grab_current()
label, name = list(widgets(dialog, ttk.Entry))[:2]
label.insert(0, "Count")
name.insert(0, "count")
button(dialog, "Spara").invoke()
pump(root)
results.check("visual field added", editor.values()[-1].name == "count")
editor.preview()
pump(root)
root.grab_current().destroy()
button(window, "Spara").invoke()
pump(root)
saved = load_actions(app.quick_actions_path)[0]
results.check("risk and edited fields saved", saved.risk == "change" and saved.parameters[-1].name == "count"
              and saved.parameters[0].name == "day")
plan = [(None, None, "demo-a", ()), (None, None, "demo-b", ())]


def confirm():
    window = root.grab_current()
    try:
        run = button(window, "Kör på 2 servrar")
        results.check("destructive run locked", run.instate(["disabled"]))
        tree = next(widgets(window, ttk.Treeview))
        x, y, w, h = tree.bbox(tree.get_children()[0])
        tree.event_generate("<Button-1>", x=x+6, y=y+6)
        next(widgets(window, ttk.Checkbutton)).invoke()
        run.invoke()
    finally:
        if window.winfo_exists():
            window.destroy()


root.after(300, confirm)
accepted = review(root, "Example", "Demo", plan, {"Example": "destroy"})
results.check("only confirmed targets run", accepted and len(plan) == 1 and plan[0][2] == "demo-b")
book = next(iter(app.books))
app.book_saved(book, book, risk="destroy")
results.check("book classification", app.book_risks.get(str(book)) == "destroy")
app.overview.history({"rows": [{"host_id": "a", "kind": "ok"}, {"host_id": "a", "kind": "failed"}]})
results.check("counts distinct servers", app.overview.counts == {"": 1, "ok": 1, "failed": 1, "deviation": 0})
results.check("no UI errors", not app.errors, app.errors)
root.destroy()
root, app = start_app(settings)
results.check("book classification after restart", app.book_risks.get(str(book)) == "destroy")
root.destroy()
results.finish()
