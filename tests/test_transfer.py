"""Export everything from one installation and import it into another."""
import json
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from fixture import PRIMARY, Results, make_sandbox, pump, start_app

import transfer  # noqa: E402 - the fixture puts src on the path
import transfer_dialogs  # noqa: E402
from assignments import fingerprint  # noqa: E402
from expectations import Rule, Rules  # noqa: E402
from ssh_core import FolderAuth, load_checks  # noqa: E402

results = Results("transfer")
PICTURE = "file:0123456789ab.png"


def primary_button(widget):
    for child in widget.winfo_children():
        if isinstance(child, ttk.Button) and child.cget("style") == "Primary.TButton":
            return child
        found = primary_button(child)
        if found is not None:
            return found
    return None


def radio(widget, text):
    for child in widget.winfo_children():
        if isinstance(child, ttk.Radiobutton) and child.cget("text") == text:
            return child
        found = radio(child, text)
        if found is not None:
            return found
    return None


# The installation that exports: assignments, rules, a category, own icons and folder login.
source = make_sandbox("transfer_from", quick_actions=[
    {"title": "Disk", "source": "df -h", "parameters": "", "targets": [{"server": PRIMARY}],
     "category": "Drift", "icon": PICTURE, "color": "blue"},
    {"title": "Minne", "source": "free -m", "parameters": "", "targets": [{"server": "demo-lab"}]},
])
root, app = start_app(source)
from PIL import Image  # noqa: E402

icon_dir = source.parent / "icons"
icon_dir.mkdir(exist_ok=True)
Image.new("RGBA", (16, 16), (200, 40, 40, 255)).save(icon_dir / PICTURE[5:])
daily = next(book for book in app.books if book.stem.startswith("Daily"))
short = next(book for book in app.books if book.stem == "Kort")
check = load_checks(daily)[1]
app.update_settings(
    app.hosts, app.books, folder_auth={("", "Labb"): FolderAuth("labuser", "", True, False)},
    assignments=app.assignments.with_book(short, (("server", PRIMARY),)),
    expectations=Rules([Rule(str(daily), check.number, fingerprint(check), ("ERROR",), ())]),
    book_categories={str(short): "Drift"},
    item_icon_choices={("book", str(short)): (PICTURE, "blue"), ("server", "demo-lab"): ("database", "teal")},
)
app.update_settings(app.hosts, app.books, order=[("server", "demo-standalone"), ("server", "demo-lab")])
export_path = source.parent.parent / f"flytt{transfer.EXTENSION}"
transfer_dialogs.filedialog.asksaveasfilename = lambda **_options: str(export_path)
dialog = app.export_installation()
pump(root)
primary_button(dialog).invoke()
pump(root)
results.check("export writes one file", export_path.is_file() and not dialog.winfo_exists())
text = export_path.read_text(encoding="utf-8")
data = json.loads(text)
results.check("file holds every part", all(part in data for part in transfer.PARTS) and data["format"] == transfer.FORMAT)
results.check("no passwords in the file", "password" not in text.casefold() and "lösenord" not in text.casefold())
results.check("workbook content goes along", any(book["cells"] and book["name"] == daily.stem for book in data["books"]))
results.check("own pictures go along", PICTURE in data["pictures"])
results.check("no errors when exporting", not app.errors, app.errors)
root.destroy()

# A different installation: one server with the same name but another address, one quick action
# with the same name, and no workbooks.
target = make_sandbox("transfer_to", quick_actions=[
    {"title": "Disk", "source": "df -k", "parameters": "", "targets": []},
])
for book in target.parent.glob("*.sshbook"):
    book.unlink()
target.write_text(json.dumps({"hosts": [
    {"id": "demo-lab", "address": "203.0.113.99", "user": "", "port": 22, "identity": "", "jump": "", "folder": None},
], "books": [], "folders": []}), encoding="utf-8")
root, app = start_app(target)
dialog = app.import_installation(str(export_path))
pump(root)
results.check("import offers to keep or replace", radio(dialog, "Behåll det som finns här") is not None
              and radio(dialog, "Ersätt med det från filen") is not None)
primary_button(dialog).invoke()
pump(root)
results.check("import closes its dialog", not dialog.winfo_exists())
results.check("servers are added", PRIMARY in app.hosts and len(app.hosts) == 7, sorted(app.hosts))
results.check("an existing server is kept", app.hosts["demo-lab"].address == "203.0.113.99")
results.check("folders and folder login come along", ("demo-gateway", "Demo/Backend") in app.folders
              and app.folder_auth.get(("", "Labb")) == FolderAuth("labuser", "", True, False))
results.check("server order comes along", app.order[:1] == [("server", "demo-standalone")], app.order)
results.check("a kept server keeps its own icon", ("server", "demo-lab") not in app.item_icons)
workbooks = (target.parent / "workbooks").resolve()
results.check("workbooks are written to the workbook folder", len(app.books) == 3
              and all(book.parent == workbooks and book.is_file() for book in app.books), list(app.books))
new_daily = next(book for book in app.books if book.stem == daily.stem)
new_short = next(book for book in app.books if book.stem == "Kort")
results.check("workbook content is the same", load_checks(new_daily) == load_checks(daily))
results.check("test suite membership comes along", app.books[new_daily] is True and app.books[new_short] is False)
results.check("categories follow the workbook", app.book_categories.get(str(new_short)) == "Drift")
results.check("assignments follow the workbook", app.assignments.book_targets(new_short) == (("server", PRIMARY),))
results.check("rules follow the workbook", app.expectations.for_cells(new_daily, load_checks(new_daily)).get(check.number)
              == (("ERROR",), (), False))
results.check("own pictures are saved", (target.parent / "icons" / PICTURE[5:]).is_file()
              and app.item_icons.get(("book", str(new_short))) == (PICTURE, "blue"))
titles = {action.title: action for action in app.quick_actions}
results.check("an existing quick action is kept", titles["Disk"].source == "df -k")
results.check("new quick actions keep their servers", titles["Minne"].targets == (("server", "demo-lab"),))
results.check("status tells what happened", "Importen klar" in app.status.get(), app.status.get())

# Again, now replacing: nothing is duplicated and the file's versions win.
outcome = app.apply_import(transfer.read_bundle(export_path), list(transfer.PARTS), replace_existing=True)
titles = {action.title: action for action in app.quick_actions}
results.check("replace overwrites the server and its icon", app.hosts["demo-lab"].address == "203.0.113.50"
              and app.item_icons.get(("server", "demo-lab")) == ("database", "teal"))
results.check("replace overwrites the quick action", titles["Disk"].source == "df -h"
              and titles["Disk"].targets == (("server", PRIMARY),) and titles["Disk"].icon == PICTURE)
results.check("replace does not duplicate", len(app.books) == 3 and len(app.quick_actions) == 2
              and len(outcome.replaced["books"]) == 3)
results.check("no errors when importing", not app.errors, app.errors)
app.close()

root, app = start_app(target)
results.check("imported things survive a restart", len(app.books) == 3 and len(app.hosts) == 7
              and app.book_categories.get(str(new_short)) == "Drift")

# Damaged or foreign files are refused with a message.
bad = target.parent / "bad.sshexport"
for content, words in (("{", "JSON"), ('{"hosts": []}', "export"), ('{"format": "ssh-workflow-export", "version": 99}',
                                                                    "nyare")):
    bad.write_text(content, encoding="utf-8")
    try:
        transfer.read_bundle(bad)
        results.check(f"refuses {content[:20]}", False)
    except ValueError as error:
        results.check(f"refuses {content[:20]}", words in str(error), str(error))
bad.write_text(json.dumps({"format": transfer.FORMAT, "version": 1, "books": [{"name": "X", "cells": "nej"}]}),
               encoding="utf-8")
try:
    transfer.read_bundle(bad)
    results.check("refuses a damaged workbook", False)
except ValueError as error:
    results.check("refuses a damaged workbook", "X" in str(error), str(error))
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
