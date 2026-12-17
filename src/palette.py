"""Find commands and open resources without running scripts."""
from tkinter import StringVar, ttk

import categories
from form_fields import modal
from i18n import tr
from theme import ACCENT_TEXT, MUTED, WELL, px


def open_item(app, tab, item):
    app.show_sidebar_tab(tab)
    app.query.set("")
    if app.category_filter.get() != categories.ALL:
        app.category_filter.set(categories.ALL)
        app.category_changed()
    if tab == "books":
        app.refresh_books(item)
        app.book_list.see(str(item))
    else:
        app.refresh_quick_actions(item, preserve_values=item == app.quick_index)
        app.open_quick_row()
        app.quick_list.see(str(item))
    app.tabs.select(app.controls_tab)


def palette(app):
    window = modal(app.root, tr("Kommandopalett"), (620, 442))
    page = ttk.Frame(window, padding=px(16))
    page.pack(fill="both", expand=True)
    ttk.Label(page, text=tr("Sök servrar, arbetsböcker, snabbåtgärder och kommandon"),
              style="Field.TLabel").pack(anchor="w", pady=(0, px(8)))
    query_text = StringVar()
    query = ttk.Entry(page, textvariable=query_text)
    query.pack(fill="x", pady=(0, px(10)))
    footer = ttk.Frame(page)
    footer.pack(side="bottom", fill="x", pady=(px(10), 0))
    ttk.Label(footer, text=tr("↑ ↓  Välj     Enter  Öppna     Esc  Stäng"), style="Hint.TLabel").pack(side="left")
    count = ttk.Label(footer, style="Hint.TLabel")
    count.pack(side="right")
    tree = ttk.Treeview(page, columns=("type",), show="tree headings", selectmode="browse")
    empty = ttk.Label(tree, text=tr("Inga träffar. Prova ett annat sökord."), style="Hint.TLabel", background=WELL)
    tree.column("type", width=px(148), anchor="e", stretch=False)
    tree.heading("#0", text=tr("Namn"), anchor="w")
    tree.heading("type", text=tr("Typ"), anchor="e")
    scroll = ttk.Scrollbar(page, command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill="both", expand=True)
    actions = [(name, tr("Kommando"), fn) for name, fn in [
        (tr("Ny server"), lambda: app.edit_host(None)), (tr("Ny arbetsbok"), lambda: app.edit_book(new=True)),
        (tr("Ny snabbåtgärd"), app.new_quick_action), (tr("Inställningar"), app.show_settings),
        (tr("Resultat"), lambda: app.tabs.select(app.results_tab)), (tr("Användarguide"), app.show_guide)]]
    actions += [(a.title, tr("Snabbåtgärd"), lambda i=i: open_item(app, "quick_actions", i))
                for i, a in enumerate(app.quick_actions)]
    actions += [(b.stem, tr("Arbetsbok"), lambda b=b: open_item(app, "books", b)) for b in app.books]
    for key, host in app.hosts.items():
        name = f"{key}  ·  {host.address}"
        actions.extend([(name, tr("Terminal"), lambda k=key: app.terminal(k)),
                        (name, "SFTP", lambda k=key: app.open_file_transfer(k))])
    icons = {name: app.icons.get(key, color, pad=(0, px(7))) for name, key, color in (
        (tr("Kommando"), "chevron_right", MUTED), (tr("Arbetsbok"), "book", MUTED),
        (tr("Snabbåtgärd"), "bolt", ACCENT_TEXT), (tr("Terminal"), "server", MUTED), ("SFTP", "folder", MUTED))}
    recent = getattr(app, "palette_recent", [])
    actions.sort(key=lambda a: recent.index(a[:2]) if a[:2] in recent else len(recent))

    def search(*_):
        terms = query_text.get().casefold().split()
        if terms == getattr(tree, "terms", None):
            return
        tree.terms = terms
        tree.delete(*tree.get_children())
        for i, (name, kind, _) in enumerate(actions):
            if all(word in (name + " " + kind).casefold() for word in terms):
                tree.insert("", "end", iid=str(i), text=name, values=(kind,), image=icons[kind])
        rows = tree.get_children()
        count.configure(text=tr("{0} träffar", len(rows)) if len(rows) != 1 else tr("1 träff"))
        if rows:
            empty.place_forget()
            tree.selection_set(rows[0])
            tree.yview_moveto(0)
        else:
            empty.place(relx=.5, rely=.5, anchor="center")

    def move(step):
        if tree.selection():
            row = tree.selection()[0]
            target = tree.next(row) if step > 0 else tree.prev(row)
            if target:
                tree.selection_set(target)
                tree.see(target)
        return "break"

    def choose(_=None):
        if tree.selection():
            name, kind, fn = actions[int(tree.selection()[0])]
            app.palette_recent = [(name, kind)] + [k for k in recent if k != (name, kind)][:4]
            window.destroy()
            fn()
        return "break"

    query_text.trace_add("write", search)
    query.bind("<Down>", lambda _: move(1))
    query.bind("<Up>", lambda _: move(-1))
    tree.bind("<Double-1>", lambda e: choose() if tree.identify_row(e.y) else None)
    window.bind("<Return>", choose)
    search()
    window.query_text = query_text
    query.focus_set()
    return "break"
