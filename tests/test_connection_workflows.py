"""Regression coverage for connection recovery, run planning and saved output."""
from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace
import tkinter as tk
from unittest.mock import patch

from fixture import PRIMARY, FakeChannel, FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle

import dialogs
import run_history
from app import App
from ssh_core import Host

results = Results("connection workflows")
settings = make_sandbox("connection_workflows")
root, app = start_app(settings, visible=True)
network = FakeNetwork(app.ssh)
short = next(book for book in app.books if book.stem == "Kort")
daily = next(book for book in app.books if book != short and app.books[book])

# A broken route is named once and skipped. A filtered-out route never enters the plan.
orphan = Host("orphan", "orphan.invalid", jump="missing")
app.update_settings(app.hosts | {orphan.id: orphan}, app.books)
app.refresh_hosts()
with patch.object(dialogs, "askyesno", return_value=True) as confirm:
    app.host_list.selection_set(("demo-database", "orphan"))
    app.book_list.selection_set(str(short))
    app.show_book()
    app.run("book")
    wait_idle(root, app)
    message = confirm.call_args.args[1]
    output = app.output.get("1.0", "end")
    results.check("workbook skips a broken route and explains it",
                  "orphan" in message and "missing" in message and "Hoppades över" in output
                  and network.logins == ["demo-database"], (message, network.logins))
    app.host_list.selection_set((PRIMARY, "orphan"))
    app.book_list.selection_set(str(daily))
    app.show_book()
    app.commands.select(next(check for check in app.commands.cards if check.selectors))
    app.run("cell")
    wait_idle(root, app)
    results.check("workbook applies the cell's host rule before testing the route",
                  "orphan" not in confirm.call_args.args[1] and PRIMARY in network.logins)

# Stop waits for the current cell and keeps the remaining targets out of the run.
release = Event()
run_on = []


def slow_run(chain, check, prompt):
    run_on.append(chain[-1].id)
    release.wait(5)
    return SimpleNamespace(returncode=0, stdout="done", stderr="")


with patch.object(app.ssh, "run", slow_run):
    app.host_list.selection_set(("demo-database", "demo-web"))
    app.book_list.selection_set(str(short))
    app.show_book()
    app.run("book")
    pump(root, 0.25)
    app.request_stop()
    results.check("stop identifies the server and current cell",
                  app.status.get().startswith(f"Stoppar efter {run_on[0]} · Kort · "), app.status.get())
    release.set()
    wait_idle(root, app)
    results.check("stop finishes only the active cell", len(run_on) == 1, run_on)

# Use a short history limit to exercise both partial and completely missing sections.
with patch.object(run_history, "MAX_OUTPUT", 30):
    app.host_list.selection_set(("demo-database", "demo-web"))
    app.run("book")
    wait_idle(root, app)
entry = app.history.entries()[0]
record = app.history.load(entry)
results.check("history records the truncation", record["output_truncated"] and len(record["output"]) == 30)
app.show_history_record(record)
rows = app.result_rows()
results.check("history distinguishes partial and missing output",
              [row["output_note"] for row in rows] == [
                  run_history.HISTORY_OUTPUT_PARTIAL, run_history.HISTORY_OUTPUT_MISSING,
              ], rows)
csv_path = settings.with_name("history.csv")
txt_path = settings.with_name("history.txt")
with patch.object(run_history.filedialog, "asksaveasfilename", side_effect=[csv_path, txt_path]):
    app.export_results()
    app.export_results()
for path in (csv_path, txt_path):
    exported = path.read_text(encoding="utf-8-sig")
    results.check(f"{path.suffix} export marks incomplete output",
                  all(row["output_note"] in exported for row in rows))


class ShellChannel(FakeChannel):
    closed = True
    eof_received = True

    def settimeout(self, _timeout):
        pass

    def invoke_shell(self):
        pass


shells = iter((ShellChannel(b"saved terminal output", -1), ShellChannel(b"normal exit", 0)))


@contextmanager
def fake_shell(chain, prompt):
    channel = next(shells)
    transport = SimpleNamespace(open_session=lambda **kwargs: channel)
    yield SimpleNamespace(get_transport=lambda: transport)


app.ssh.connect = fake_shell
App.terminal(app, "demo-database")
pane = app.terminals[-1]
pump(root, 0.4)
results.check("a broken terminal retains its output and can reconnect",
              pane in app.terminals and pane.reconnect.winfo_ismapped()
              and "saved terminal output" in pane.display.get("1.0", "end"))
pane.reconnect.invoke()
pump(root, 0.4)
results.check("reconnect uses the same tab and a clean exit closes it", pane not in app.terminals)

# Profile tests authenticate each hop with the dialog's current values, then close the test logins.
network.logins.clear()
app.edit_host(app.hosts[PRIMARY])
profile = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
form = profile.winfo_children()[0]
test = next(button for child in form.winfo_children() for button in child.winfo_children()
            if button.winfo_class() == "TButton" and button.cget("text") == "Testa anslutning")
test.invoke()
pump(root, 0.4)
results.check("connection test completes both hops and releases its connections",
              network.logins == [app.hosts[PRIMARY].jump, PRIMARY]
              and all(not network.transports[host][-1].is_active() for host in network.logins)
              and any("Inloggningen lyckades" in child.cget("text") for child in form.winfo_children()
                      if child.winfo_class() == "TLabel"))
profile.destroy()
results.check("no UI errors", not app.errors, app.errors)
root.destroy()
results.finish()
