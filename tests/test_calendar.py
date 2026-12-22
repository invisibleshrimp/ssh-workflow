"""Click through the date pickers and verify the command seen by a fake SSH server."""
import json
from tkinter import ttk

from fixture import FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle
import dialogs
from quick_actions import QuickParameter
from workbook_editor import WorkbookEditor


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def button(parent, text):
    return next(b for b in widgets(parent, ttk.Button) if b.cget("text") == text)


results = Results("calendar")
settings = make_sandbox("calendar", quick_actions=[{
    "title": "Example", "source": "true",
    "parameters": "day:date = Day\nwhen:datetime = Time\nend = Datum för avaktivering"}])
root, app = start_app(settings, visible=True, geometry="910x650+20+20")
host = list(app.hosts)[-1]
network = FakeNetwork(app.ssh, outputs={host: (b"example", 1)})
app.show_sidebar_tab("quick_actions")
app.refresh_quick_actions(0)
pump(root)
day, timed, automatic = [b for b in widgets(app.quick_form, ttk.Button) if b.cget("text") == "Välj datum"]
automatic.invoke()
button(root.grab_current(), "14").invoke()
results.check("automatic deactivation date", app.quick_fields["end"].get().endswith("-14"))
results.check("automatic compound date", QuickParameter("end", "Slutdatum").calendar_kind == "date")
results.check("automatic English date", QuickParameter("endDate", "End").calendar_kind == "date")
results.check("automatic timestamp", QuickParameter("start", "Datum och tid").calendar_kind == "datetime")
results.check("text override", not QuickParameter("date", "Datum", "text").calendar_kind)
results.check("password takes priority", not QuickParameter("password", "Datum").calendar_kind)
results.check("unrelated field", not QuickParameter("update", "Update").calendar_kind)
results.check("manual values unchanged", QuickParameter("end", "Datum").normalize("never") == "never")
results.check("calendar fits narrow form", day.winfo_x() + day.winfo_width() <= app.quick_canvas.winfo_width())
app.quick_fields["day"].set("2024-01-31")
day.invoke()
button(root.grab_current(), "›").invoke()
button(root.grab_current(), "29").invoke()
results.check("leap day", app.quick_fields["day"].get() == "2024-02-29")
app.quick_fields["when"].set("2025-03-01 12:34:56")
timed.invoke()
pump(root, 0.1)
last = button(root.grab_current(), "31")
results.check("sixth week visible", last.winfo_ismapped() and last.winfo_y() + last.winfo_height() <= last.master.winfo_height())
last.invoke()
results.check("time retained", app.quick_fields["when"].get() == "2025-03-31 12:34:56")
day.invoke()
button(root.grab_current(), "Avbryt").invoke()
results.check("cancel preserves input", app.quick_fields["day"].get() == "2024-02-29")

editor = WorkbookEditor(root, settings.parent, None, lambda *_: None)
editor.insert_date.invoke()
dialog = root.grab_current()
button(dialog, "Välj datum").invoke()
button(root.grab_current(), "12").invoke()
results.check("nested calendar returns to editor dialog", root.grab_current() == dialog)
button(dialog, "Infoga fast datum").invoke()
results.check("fixed date inserted", editor.text.get("1.0", "end-1c").endswith("-12"))
editor.text.delete("1.0", "end")
editor.text.insert("1.0", "2024-02-01 09:15:00")
editor.text.tag_add("sel", "1.0", "end-1c")
editor.insert_date.invoke()
dialog = root.grab_current()
button(dialog, "Välj datum").invoke()
button(root.grab_current(), "29").invoke()
button(dialog, "Infoga fast datum").invoke()
results.check("replace a selected timestamp", editor.text.get("1.0", "end-1c") == "2024-02-29 09:15:00")
editor.text.delete("1.0", "end")
editor.insert_date.invoke()
button(root.grab_current(), "Fråga vid körning").invoke()
token = editor.text.get("1.0", "end-1c")
results.check("date field inserted", token == "{{ssh:date:Datum}}")
editor.window.destroy()
book = next(b for b in app.books if b.stem == "Kort")
source = f'echo "{token} {token}"'
book.write_text(json.dumps([{"kind": 2, "language": "shellscript", "value": source}]), encoding="utf8")
app.show_sidebar_tab("books")
app.host_list.selection_set(host)
app.refresh_books(book)
app.show_book(reload=True)
pump(root)
reviews = []
dialogs.askyesno = lambda title, message, **kw: reviews.append(message) or True


def fill():
    window = root.grab_current()
    try:
        entries = list(widgets(window, ttk.Entry))
        results.check("one input for repeated field", len(entries) == 1)
        entries[0].insert(0, "2024-02-30")
        button(window, "Granska körning").invoke()
        results.check("invalid day blocked", window.winfo_exists() and not reviews)
        button(window, "Välj datum").invoke()
        button(root.grab_current(), "15").invoke()
        button(window, "Granska körning").invoke()
    finally:
        if window.winfo_exists():
            window.destroy()


root.after(150, lambda: button(root.grab_current(), "Avbryt").invoke())
app.run("book")
results.check("cancel prevents execution", not reviews and not app.busy)
root.after(150, fill)
app.run("book")
wait_idle(root, app)
value = next(iter(app.run_dates.values()))
results.check("review includes date", value.endswith("-15") and value in reviews[-1])
results.check("original unchanged", app.checks[0].source == source and token in book.read_text(encoding="utf8"))
app.retry_failed("failed")
wait_idle(root, app)
results.check("retry keeps chosen date", len(reviews) == 2 and value in reviews[-1])
commands = [c.command for sessions in network.transports.values() for t in sessions for c in t.channels]
results.check("only selected dates reach SSH", commands == [f'echo "{value} {value}"'] * 2, commands)
results.check("no UI errors", not app.errors, app.errors)
app.close()
results.finish()
