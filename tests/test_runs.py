"""Runs: exit codes, output rules (Avvikelse), TTY, sudo password prompts and the run modes."""
from fixture import PRIMARY, FakeNetwork, Results, make_sandbox, start_app, wait_idle

import ssh_session

results = Results("runs")
root, app = start_app(make_sandbox("runs"))
outputs = {
    "demo-database": (b"Slave_IO_Running: Yes\r\nLast_Errno: 0\r\nScript done\r\n", 0),
    "demo-web": (b"Slave_IO_Running: No\r\nLast_Errno: 1062\r\nScript done\r\n", 0),
    "demo-standalone": (b"mysql: command not found\r\n", 127),
}
network = FakeNetwork(app.ssh, outputs=outputs)
books = {book.stem: book for book in app.books}


def run(book, hosts, mode="book"):
    app.host_list.selection_set(hosts)
    app.book_list.selection_set(str(book))
    app.show_book()
    if mode == "cell":
        app.commands.select(next(check for check in app.commands.cards if check.selectors))
    app.run(mode)
    wait_idle(root, app)
    return {app.run_list.item(row, "text"): app.run_list.item(row, "values")[0] for row in app.run_list.get_children()}


hosts = ("demo-database", "demo-web", "demo-standalone")
statuses = run(books["Kort"], hosts)
results.check("exit code decides without rules",
              statuses == {"demo-database": "Godkänd", "demo-web": "Godkänd", "demo-standalone": "Slutkod 127"}, statuses)
pty = network.transports["demo-database"][-1].channels[-1].pty
results.check("runs ask for a dumb, wide TTY", pty and pty["term"] == "dumb" and pty["width"] >= 1000, pty)

short = books["Kort"]
app.book_list.selection_set(str(short))
app.show_book()
cell = app.checks[0]
app.update_settings(app.hosts, app.books,
                    expectations=app.expectations.with_cell(short, cell, app.checks, ["Running: No"], ["Last_Errno: 0"]))
statuses = run(short, hosts)
results.check("broken output becomes Avvikelse",
              statuses == {"demo-database": "Godkänd", "demo-web": "Avvikelse", "demo-standalone": "Slutkod 127"}, statuses)
output = app.output.get("1.0", "end")
results.check("output says why", "Avvikelse: utskriften innehåller Running: No" in output, output[-300:])
results.check("status bar counts the deviation", "2 misslyckades" in app.status.get(), app.status.get())

# Each server row points at its part of the output.
rows = {app.run_list.item(row, "text"): row for row in app.run_list.get_children()}
results.check("every result row has an output section", set(app.result_sections) == set(rows.values()))
app.run_list.selection_set(rows["demo-web"])
root.update()
focus = app.output.tag_ranges("focus_section")
marked = app.output.get(focus[0], focus[1]) if focus else ""
results.check("clicking a row highlights its output", marked.startswith("demo-web · ")
              and "Running: No" in marked and "Running: Yes" not in marked and "not found" not in marked, marked)
top = app.output.index("@0,0")
results.check("output scrolled to the server", app.output.compare(top, "<=", focus[0])
              and app.output.bbox(focus[0]) is not None, (top, focus[0]))


def shown():
    return app.output.tk.call(app.output, "get", "-displaychars", "1.0", "end")


app.only_problems.set(True)
app.apply_output_filter()
results.check("filter hides servers without problems", "Running: Yes" not in shown()
              and "Running: No" in shown() and "not found" in shown(), shown()[-400:])
results.check("filter keeps the full text for copying", "Running: Yes" in app.output.get("1.0", "end"))
results.check("filter hides passed servers in the table too", rows["demo-database"] not in app.run_list.get_children()
              and rows["demo-web"] in app.run_list.get_children(), app.run_list.get_children())
results.check("export still has every server", len(app.result_rows()) == 3, app.result_rows())
app.only_problems.set(False)
app.apply_output_filter()
root.update()
results.check("filter off shows every server again", "Running: Yes" in shown()
              and list(app.run_list.get_children()) == list(rows.values()), app.run_list.get_children())

# Copy only the selection.
app.output.tag_add("sel", focus[0], f"{focus[0]} lineend")
app.copy_selection()
results.check("copy selected text only", root.clipboard_get() == app.output.get(focus[0], f"{focus[0]} lineend"),
              root.clipboard_get())
app.output.tag_remove("sel", "1.0", "end")

# Servers with problems get a mark in the tree.
marks = {iid: severity for iid, (_image, _text, severity) in app.host_marks.marks.items()}
results.check("tree marks problem servers", marks == {"demo-web": 1, "demo-standalone": 2}, marks)
app.run_list.selection_remove(app.run_list.selection())
app.show_host_result("demo-standalone")
results.check("mark opens the server's result", app.run_list.selection() == (rows["demo-standalone"],),
              app.run_list.selection())

# Unsupported cells are skipped and named in the output; the other cells still run.
app.host_list.selection_set((PRIMARY,))
app.book_list.selection_set(str(books["Daily check - Exempel produktion"]))
app.show_book()
app.run("book")
wait_idle(root, app)
output = app.output.get("1.0", "end")
results.check("unsupported cell is skipped, the rest runs",
              "hoppades över, cellen stöds inte: Textcellen behöver en interpreter" in output
              and len(app.run_list.get_children()) >= 3, output[:400])
try:
    app.commands.select(next(check for check in app.commands.cards if check.unsupported))
    app.run("cell")
    results.check("an unsupported cell cannot run on its own", False, "no error")
except ValueError as error:
    results.check("an unsupported cell cannot run on its own", "interpreter" in str(error), error)

statuses = run(books["Daily check - Exempel produktion"], (PRIMARY, "demo-database"), mode="cell")
results.check("#@ host rule filters a single cell run", list(statuses) == [PRIMARY.rsplit("/", 1)[-1]], statuses)
results.check("a new run replaces the tree marks", not app.host_marks.marks, app.host_marks.marks)

# sudo asking for a password fails fast instead of waiting for the timeout.
prompt_channel = ssh_session.read_result.__globals__["SudoPasswordRequired"]
fake = __import__("fixture").FakeChannel(b"[sudo] password for fzp922: ")
try:
    ssh_session.read_result(fake, tty=True)
    results.check("sudo prompt fails fast", False, "no error")
except prompt_channel as error:
    results.check("sudo prompt fails fast", "NOPASSWD" in str(error), error)
done = ssh_session.read_result(__import__("fixture").FakeChannel(b"a\r\nb\r\n"), tty=True)
results.check("CR LF shown as plain lines", done.stdout == "a\nb\n", repr(done.stdout))
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
