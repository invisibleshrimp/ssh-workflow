"""Persistent selections, local shortcuts and retry scope. No live SSH."""
from dataclasses import replace

from fixture import FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle
import dialogs
from ui_actions import context_menu

results = Results("selection_retry")
settings = make_sandbox("selection_retry", quick_actions=[{"title": "Check", "source": "hostname"}])
root, app = start_app(settings)
first, second = list(app.hosts)[-2:]
FakeNetwork(app.ssh, outputs={second: (b"failed", 1)})
app.host_list.selection_set(first)
app.query.set(second)
app.host_list.selection_set(second)
pump(root)
results.check("hidden selection retained", set(app.selected_hosts()) == {first, second}
              and app.visible_hosts() == (second,) and app.hidden_hosts == (first,))
app.query.set("")
pump(root)
results.check("restored after filtering", set(app.visible_hosts()) == {first, second})
app.query.set(second)
app.clear_host_selection()
results.check("clear includes hidden items", not app.selected_hosts())
app.query.set("")
app.host_list.selection_set((first, second))
app.query.set(second)
book = next(b for b in app.books if b.stem == "Kort")
app.refresh_books(book)
pump(root)
for tab, item in (("hosts", first), ("books", str(book)), ("quick_actions", "Check")):
    menu = context_menu(root)
    app.favorite_command(menu, tab, item)
    menu.entries[0].command()
    results.check("favorite " + tab, app.favorites[tab] == [item])
asked = []
dialogs.askyesno = lambda title, message, **kw: asked.append((message, list(kw["plan"]))) or True
app.run("book")
wait_idle(root, app)
results.check("review includes hidden host", first in asked[0][0] and len(asked[0][1]) == 2, asked)
results.check("only failed host can retry", len(app.retry_items) == 1 and app.retry_items[0][3] == second)
original = app.effective_hosts[second]
app.effective_hosts[second] = replace(original, address="192.0.2.99")
try:
    app.retry_failed("failed")
except ValueError:
    pass
results.check("changed route blocks retry", len(asked) == 1)
app.effective_hosts[second] = original
app.retry_failed("failed")
wait_idle(root, app)
results.check("only failed pair retried", [(b, h) for b, _, h, _ in asked[-1][1]] == [(book, second)])
app.expectations = app.expectations.with_cell(book, app.checks[0], app.checks, [], ["absent"])
app.run("book")
wait_idle(root, app)
results.check("separate errors and deviations", {r[0] for r in app.retry_items} == {"failed", "deviation"})
app.retry_failed("deviation")
wait_idle(root, app)
results.check("deviation keeps rule and target", [r[2] for r in asked[-1][1]] == [first]
              and [r[0] for r in app.retry_items] == ["deviation"])
app.show_sidebar_tab("quick_actions")
app.quick_list.selection_set("0")
app.open_quick_row()
app.run_quick_action()
wait_idle(root, app)
app.retry_failed("failed")
wait_idle(root, app)
results.check("quick retry excludes successful host", len(asked) == 6 and [r[2] for r in asked[-1][1]] == [second])
app.show_history_record(app.history.load(app.history.entries()[0]))
results.check("history cannot retry stale checks", not app.retry_items and not app.retry_bar.winfo_manager())
results.check("no errors", not app.errors, app.errors)
app.close()
root, app = start_app(settings)
results.check("shortcuts restored", app.favorites["hosts"] == [first] and app.recent_items["hosts"][0] == second
              and app.recent_items["quick_actions"] == ["Check"] and app.recent_items["books"][0] == str(book))
root.destroy()
results.finish()
