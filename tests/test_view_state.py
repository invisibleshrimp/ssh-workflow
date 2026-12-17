"""The view survives a restart: open folders, selected servers, open workbook and cell, tab, filters."""
from fixture import Results, make_sandbox, pump, start_app

from host_tree import folder_iid  # noqa: E402 - the fixture puts src on the path

results = Results("view_state")
quick = [
    {"title": "Disk", "source": "df -h", "parameters": "", "targets": [], "empty_is_no_match": False},
    {"title": "Minne", "source": "free -m", "parameters": "", "targets": [], "empty_is_no_match": False},
]
settings = make_sandbox("view_state", quick_actions=quick)
EXEMPEL, LABB = folder_iid("", "Exempel"), folder_iid("", "Labb")

root, app = start_app(settings, visible=True, geometry="1100x700+40+40")
results.check("folders start open", app.host_list.item(EXEMPEL, "open") in (1, True, "1"))
app.host_list.item(EXEMPEL, open=False)
app.host_list.selection_set(("demo-database", "demo-lab"))
daily = next(book for book in app.books if book.stem.startswith("Daily"))
app.show_sidebar_tab("books")
app.book_list.selection_set(str(daily))
app.show_book()
cell = next(check for check in app.checks if check.number == 4)
app.commands.select(cell)
app.only_problems.set(True)
app.quick_list.selection_set("1")
pump(root)
# Fold the server pills with their heading; it applies everywhere and is remembered.
pills = app.book_pills
results.check("server pills start open", pills is not None and not pills.collapsed and pills.area.winfo_manager())
pills.toggle_button.invoke()
pump(root)
results.check("heading folds the pills away", pills.collapsed and not pills.area.winfo_manager()
              and app.pills_collapsed)
app.close()  # Saves window.json like closing the window does.

root, app = start_app(settings, visible=True, geometry="1100x700+40+40")
pump(root)
results.check("closed folder stays closed", str(app.host_list.item(EXEMPEL, "open")).casefold() in ("0", "false"),
              app.host_list.item(EXEMPEL, "open"))
results.check("other folders stay open", str(app.host_list.item(LABB, "open")).casefold() in ("1", "true"))
results.check("selected servers come back", set(app.selected_hosts()) == {"demo-database", "demo-lab"},
              app.selected_hosts())
results.check("open workbook comes back", app.preview_book == daily, app.preview_book)
results.check("open cell comes back", app.commands.selected is not None and app.commands.selected.number == 4,
              app.commands.selected)
results.check("sidebar tab comes back", app.sidebar_tab == "books", app.sidebar_tab)
results.check("results filter comes back", app.only_problems.get() is True)
results.check("quick action comes back", app.selected_quick_index() == 1, app.selected_quick_index())
results.check("folded server pills stay folded", app.pills_collapsed and app.book_pills is not None
              and app.book_pills.collapsed and not app.book_pills.area.winfo_manager())
app.show_sidebar_tab("quick_actions")
pump(root)
results.check("quick action pills are folded too", app.quick_pills is None or app.quick_pills.collapsed)
app.book_pills.toggle_button.invoke()
pump(root)
results.check("opening one opens the others", not app.pills_collapsed
              and (app.quick_pills is None or not app.quick_pills.collapsed))
app.book_pills.toggle_button.invoke()
pump(root)
app.show_sidebar_tab("books")

# A search shows every folder open, but the saved state keeps the folders as they were.
app.show_sidebar_tab("hosts")
app.query.set("demo-database")
pump(root)
app.show_sidebar_tab("quick_actions")
pump(root)
app.close()

root, app = start_app(settings, visible=True, geometry="1100x700+40+40")
pump(root)
results.check("folder still closed after a search", str(app.host_list.item(EXEMPEL, "open")).casefold() in (
    "0", "false"), app.host_list.item(EXEMPEL, "open"))
results.check("quick action tab opens with its action", app.sidebar_tab == "quick_actions"
              and app.quick_workspace_visible and app.quick_title.cget("text") == "Minne",
              (app.sidebar_tab, app.quick_title.cget("text")))

# A damaged or outdated window.json is ignored.
app.close()
settings.with_name("window.json").write_text('{"open_branches": "x", "selected_hosts": [1, "gone"], "cell": "a",'
                                             ' "sidebar_tab": "nope", "book": 5}', encoding="utf-8")
root, app = start_app(settings)
results.check("odd saved values are ignored", app.sidebar_tab == "hosts" and not app.selected_hosts()
              and not app.errors, app.errors)
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
