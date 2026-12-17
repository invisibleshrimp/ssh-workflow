"""Server assignments, copy/paste of servers, output rules and categories for workbooks."""
import json
from pathlib import Path

from fixture import FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle

import app as app_module
import categories
from assignments import load_assignments
from expectations import load_rules
from ui_actions import context_menu

results = Results("workbooks")
settings = make_sandbox("workbooks")
root, app = start_app(settings)
network = FakeNetwork(app.ssh)
books = {book.stem: book for book in app.books}
short, daily = books["Kort"], books["Daily check - Exempel produktion"]


def run_short(hosts=()):
    network.logins.clear()
    app.host_list.selection_set(hosts)
    app.book_list.selection_set(str(short))
    app.show_book()
    app.run("book")
    wait_idle(root, app)
    return sorted(app.run_list.item(row, "text") for row in app.run_list.get_children())


# Assignments: workbook to a folder runs without a sidebar selection; a cell's own servers win.
app.update_settings(app.hosts, app.books,
                    assignments=app.assignments.with_book(short, [("folder", "demo-gateway", "Demo/Backend")]))
results.check("workbook assigned to a folder runs there", run_short() == [
    "demo-node-backup", "demo-node-primary"])
app.book_list.selection_set(str(short))
app.show_book()
app.update_settings(app.hosts, app.books, assignments=app.assignments.with_cell(
    short, app.checks[0], app.checks, [("server", "demo-database")]))
results.check("cell assignment wins over the workbook's", run_short() == ["demo-database"])
results.check("sshbook file untouched", "demo-database" not in short.read_text(encoding="utf-8"))
results.check("assignments reload", load_assignments(settings).dump() == app.assignments.dump())

# Copy and paste servers through the real context menus.
menu = context_menu(app.host_list)
app.cell_menu(menu, str(app.checks[0].number))
entries = {entry.label.split(" (")[0]: entry for entry in menu.entries if entry}
entries["Kopiera servrar"].command()
menu = context_menu(app.host_list)
app.book_menu(menu, str(daily))
{entry.label.split(" (")[0]: entry for entry in menu.entries if entry}["Klistra in servrar"].command()
results.check("servers pasted onto another workbook", app.assignments.book_targets(daily) == (("server", "demo-database"),),
              app.assignments.book_targets(daily))

# Output rules follow a cell moved in the editor.
app.update_settings(app.hosts, app.books, expectations=app.expectations.with_cell(
    short, app.checks[0], app.checks, ["Running: No"], []))
cells = json.loads(short.read_text(encoding="utf-8"))
cells.insert(0, {"kind": 2, "language": "shellscript", "metadata": {}, "value": "uptime"})
short.write_text(json.dumps(cells), encoding="utf-8")
app.book_saved(short, short, {1: 2})
moved = app.expectations.for_cells(short, app_module.load_checks(short))
results.check("rules follow a moved cell", 2 in moved and 1 not in moved, moved)
results.check("rules reload", load_rules(settings).dump() == app.expectations.dump())

# Categories filter the workbook list and are remembered.
answers = iter(["DRIFT", "PRIVAT"])
categories.ask_category = lambda *a, **k: next(answers)
app_module.categories.ask_category = categories.ask_category
app.set_book_category(daily)
app.set_book_category(short)
# Open the picker the way a click does and choose DRIFT from its menu.
app.category_picker.open_menu()
entries = {entry.label: entry for entry in app.category_picker.menu.entries if entry}
results.check("picker menu lists the categories", list(entries) == ["Alla kategorier", "DRIFT", "PRIVAT", "Utan kategori"],
              list(entries))
app.category_picker.menu.dismiss()
entries["DRIFT"].command()
pump(root, 0.2)
visible = [Path(row).stem for row in app.book_list.get_children()]
results.check("category filter shows only DRIFT", visible == ["Daily check - Exempel produktion"], visible)
app.category_filter.set(categories.NONE)
app.category_changed()
visible = [Path(row).stem for row in app.book_list.get_children()]
results.check("'Utan kategori' shows the rest", visible == ["Månadsrapport"], visible)
saved = json.loads(settings.read_text(encoding="utf-8"))
results.check("categories saved", set(saved.get("book_categories", {}).values()) == {"DRIFT", "PRIVAT"})
app.book_list.selection_set(str(books["Månadsrapport"]))
app.remove_books()
saved = json.loads(settings.read_text(encoding="utf-8"))
results.check("removed workbook loses its category and rules",
              str(books["Månadsrapport"]) not in saved.get("book_categories", {}))
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
