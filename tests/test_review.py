"""Keyboard shortcuts, server pills in the workbook header, run history with export, and terminals from results."""
import csv

from fixture import FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle

import dialogs  # noqa: E402 - the fixture puts src on the path
import run_history  # noqa: E402

results = Results("review")
settings = make_sandbox("review")
root, app = start_app(settings, visible=True, geometry="1200x720+40+40")
root.attributes("-topmost", True)
pump(root, 0.3)

# Ctrl+K is written out, as on Windows.
results.check("search shows Ctrl+K", app.search_shortcut.cget("text") == "Ctrl+K", app.search_shortcut.cget("text"))

# --- Server pills in the workbook header ------------------------------------
FakeNetwork(app.ssh, outputs={
    "demo-database": (b"Slave_IO_Running: Yes\r\n", 0),
    "demo-web": (b"Slave_IO_Running: No\r\n", 0),
    "demo-standalone": (b"mysql: command not found\r\n", 127)})
short = next(book for book in app.books if book.stem == "Kort")
app.show_sidebar_tab("books")
app.book_list.selection_set(str(short))
app.show_book()
pump(root)
results.check("no pills without servers", app.book_pills is None)
results.check("button to pick servers on the workbook tab", app.pick_hosts_button.winfo_manager() == "pack")
app.host_list.selection_set(("demo-database", "demo-web", "demo-standalone"))
pump(root)
pills = app.book_pills
results.check("pills for the selected servers", pills is not None and sorted(pills.pills) == [
    "demo-database", "demo-standalone", "demo-web"], pills and list(pills.pills))
pills.pills["demo-standalone"].invoke()
pump(root)
results.check("a server can be switched off", app.book_excluded == {"demo-standalone"}, app.book_excluded)
results.check("sidebar selection unchanged", len(app.selected_hosts()) == 3, app.selected_hosts())

questions = []
dialogs.askyesno = lambda title, message, **_options: questions.append(message) or True
app.run("book")
wait_idle(root, app)
servers = sorted(app.run_list.item(row, "text") for row in app.run_list.get_children())
results.check("switched-off server left out of the run", servers == ["demo-database", "demo-web"], servers)
results.check("confirmation names the left-out server",
              questions and "Avmarkerade för den här körningen:\ndemo-standalone" in questions[-1], questions[-1:])

pills = app.book_pills
pills.set_all(False)
pump(root)
results.check("nothing ticked: run button off", app.run_book.instate(["disabled"]))
pills.set_all(True)
pump(root)
results.check("ticked again: run button on", not app.run_book.instate(["disabled"]))

# --- Run history --------------------------------------------------------------
entries = app.history.entries()
results.check("finished run saved", len(entries) == 1 and entries[0]["title"] == "Kort" and entries[0]["total"] == 2,
              entries)
first_label = app.history_choice.get()
results.check("picker shows the saved run", first_label == run_history.short_label(entries[0]), first_label)
app.run("book")
wait_idle(root, app)
results.check("second run saved too", len(app.history.entries()) == 2)
results.check("newest run first", app.history.entries()[0]["total"] == 3, app.history.entries())
app.history_choice.choose(first_label)
pump(root)
servers = sorted(app.run_list.item(row, "text") for row in app.run_list.get_children())
results.check("earlier run shown again", servers == ["demo-database", "demo-web"], servers)
output = app.output.get("1.0", "end-1c")
results.check("its output comes back", "Slave_IO_Running: No" in output and "command not found" not in output)
row = next(row for row in app.run_list.get_children() if app.run_list.item(row, "text") == "demo-web")
app.run_list.selection_set(row)
pump(root)
focus = app.output.get("focus_section.first", "focus_section.last")
results.check("clicking a row still finds its output", "demo-web" in focus and "Running: No" in focus, focus)

# Export: CSV for Excel and plain text.
folder = settings.parent
saves = iter([str(folder / "export.csv"), str(folder / "export.txt")])
original_save = run_history.filedialog.asksaveasfilename
run_history.filedialog.asksaveasfilename = lambda **_options: next(saves)
try:
    app.export_results()
    app.export_results()
finally:
    run_history.filedialog.asksaveasfilename = original_save
with open(folder / "export.csv", encoding="utf-8-sig", newline="") as handle:
    table = list(csv.reader(handle, delimiter=";"))
results.check("CSV has a header and one row per server", len(table) == 3 and table[0][:3] == [
    "Server", "Resultat", "Tid"], table[:1])
results.check("CSV row has the server's output", any(
    line[0] == "demo-web" and "Running: No" in line[4] for line in table[1:]), table)
results.check("text export is the output", "Slave_IO_Running" in (folder / "export.txt").read_text(encoding="utf-8"))

# --- Double-click a result to open a terminal --------------------------------
opened = []
app.terminal = lambda host_id=None: opened.append(host_id)
app.tabs.select(app.results_tab)
pump(root)
row = app.run_list.get_children()[0]
x, y, _width, height = app.run_list.bbox(row)
for _click in range(2):  # Two quick clicks make Tk's double-click.
    app.run_list.event_generate("<ButtonPress-1>", x=x + 20, y=y + height // 2)
    app.run_list.event_generate("<ButtonRelease-1>", x=x + 20, y=y + height // 2)
pump(root)
results.check("double-click opens a terminal to the server", opened == [app.result_sections[row][3]], opened)

# --- Keyboard shortcuts --------------------------------------------------------
calls = []
app.run = lambda mode: calls.append(("run", mode))
app.edit_selected = lambda: calls.append("edit server")
app.edit_book = lambda **options: calls.append(("edit book", options))
app.remove_selected = lambda: calls.append("remove server")
app.remove_books = lambda: calls.append("remove books")


def press(widget, sequence):
    widget.focus_force()
    pump(root, 0.1)
    widget.event_generate(sequence)
    pump(root, 0.1)


app.tabs.select(app.controls_tab)
app.show_sidebar_tab("hosts")
press(app.host_list, "<Control-Key-t>")
results.check("Ctrl+T opens a terminal", opened[-1:] == [None], opened)
press(app.host_list, "<Control-Key-e>")
results.check("Ctrl+E edits the server", calls[-1:] == ["edit server"], calls)
press(app.host_list, "<Key-Delete>")
results.check("Delete removes from the server list", calls[-1:] == ["remove server"], calls)
press(app.host_list, "<Control-Key-r>")
results.check("Ctrl+R runs the workbook", calls[-1:] == [("run", "book")], calls)
press(app.host_list, "<Control-Shift-Key-R>")
results.check("Ctrl+Shift+R runs the test suite", calls[-1:] == [("run", "suite")], calls)
before = len(calls)
press(app.search, "<Key-Delete>")
results.check("Delete in the search field removes nothing", len(calls) == before, calls[before:])
app.show_sidebar_tab("books")
press(app.book_list, "<Key-Delete>")
results.check("Delete removes from the workbook list", calls[-1:] == ["remove books"], calls)
press(app.book_list, "<Control-Key-e>")
results.check("Ctrl+E edits the workbook", calls[-1:] == [("edit book", {})], calls)
check = app.checks[0]
app.commands.select(check)
press(app.commands.cards[check][1], "<Control-Key-r>")
results.check("Ctrl+R on a cell runs the cell", calls[-1:] == [("run", "cell")], calls)
press(app.commands.cards[check][1], "<Control-Key-e>")
results.check("Ctrl+E on a cell edits the cell", calls[-1:] == [("edit book", {"cell": check.number})], calls)

# --- Clearing the history -------------------------------------------------------
dialogs.askyesno = lambda *_args, **_options: True
app.clear_history()
results.check("history cleared", app.history.entries() == [] and not list(
    (settings.parent / "history").glob("2*.json")))
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
