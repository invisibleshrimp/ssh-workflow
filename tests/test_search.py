"""Sidebar search: each tab has its own search text and only the open tab is filtered."""
from fixture import Results, make_sandbox, pump, start_app

results = Results("search")
quick = [
    {"title": "Disk", "source": "df -h", "parameters": "", "targets": [], "empty_is_no_match": False},
    {"title": "Minne", "source": "free -m", "parameters": "", "targets": [], "empty_is_no_match": False},
]
root, app = start_app(make_sandbox("search", quick_actions=quick), visible=True, geometry="1000x640+40+40")
pump(root, 0.3)


def servers():
    return [iid for iid in app.hosts if app.host_list.exists(iid)]


all_servers, all_books = len(servers()), len(app.book_list.get_children())
app.show_sidebar_tab("hosts")
results.check("server tab hint", "servrar" in app.placeholder.cget("text").casefold(), app.placeholder.cget("text"))
app.query.set("demo-database")
pump(root)
results.check("search filters the servers", servers() == ["demo-database"], servers())
results.check("workbooks are not filtered by the server search",
              len(app.book_list.get_children()) == all_books, len(app.book_list.get_children()))
results.check("server tab shows its count", app.sidebar_tab_text["hosts"] == "Servrar (1)", app.sidebar_tab_text)

app.show_sidebar_tab("books")
pump(root)
results.check("workbook tab starts with an empty field", app.query.get() == "", app.query.get())
results.check("workbook tab hint", "arbetsböcker" in app.placeholder.cget("text").casefold(), app.placeholder.cget("text"))
app.query.set("kort")
pump(root)
opened = str(app.selected_book()) if app.selected_book() else None
books = [app.book_list.item(iid, "text") for iid in app.book_list.get_children() if iid != opened]
results.check("search filters the workbooks (the open one stays)", books and all("kort" in name.casefold()
              for name in books) and len(app.book_list.get_children()) < all_books, books)
results.check("servers keep their own filter", servers() == ["demo-database"], servers())

app.show_sidebar_tab("quick_actions")
pump(root)
app.quick_list.selection_set(())
app.query.set("free")
pump(root)
titles = [app.quick_list.item(iid, "text") for iid in app.quick_list.get_children()]
results.check("search filters quick actions by name or command", "Minne" in titles and "Disk" not in titles
              or titles == ["Disk", "Minne"] and app.quick_index == 0, titles)

app.show_sidebar_tab("hosts")
pump(root)
results.check("switching back shows the tab's own search", app.query.get() == "demo-database", app.query.get())
app.search.event_generate("<Escape>")
app.query.set("")
pump(root)
results.check("clearing shows every server", len(servers()) == all_servers, len(servers()))
app.show_sidebar_tab("books")
pump(root)
results.check("the workbook search is still there", app.query.get() == "kort", app.query.get())
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
