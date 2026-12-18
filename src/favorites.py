"""Local shortcuts for the active sidebar tab."""
from tkinter import ttk

from i18n import tr
from palette import open_item
from theme import px
from ui_actions import context_menu, popup_menu


class FavoritesMixin:
    def load_shortcuts(self):
        def read(key):
            data = self.saved_window.get(key)
            result = {}
            for tab in ("hosts", "books", "quick_actions"):
                items = data.get(tab) if isinstance(data, dict) else None
                result[tab] = list(dict.fromkeys(i for i in items if isinstance(i, str))) if isinstance(items, list) else []
            return result

        self.favorites = read("favorites")
        self.recent_items = read("recent_items")
        self.track_usage = False

    def used(self, tab, key):
        if self.track_usage:
            self.recent_items[tab] = [key] + [k for k in self.recent_items[tab] if k != key][:9]

    def replace_shortcut(self, tab, key, replacement=None):
        for source in (self.favorites, self.recent_items):
            if key in source[tab]:
                items = [replacement if k == key else k for k in source[tab]]
                source[tab] = list(dict.fromkeys(k for k in items if k is not None))

    def favorite_command(self, menu, tab, key):
        items = self.favorites[tab]

        def toggle():
            if key in items:
                items.remove(key)
            else:
                items.insert(0, key)
            self.status.set(tr("Favoriter uppdaterade."))

        menu.add_command(label=tr("Ta bort från favoriter") if key in items else tr("Lägg till i favoriter"),
                         command=toggle, icon="remove" if key in items else "add")

    def build_shortcuts(self, sidebar):
        bar = ttk.Frame(sidebar, style="Sidebar.TFrame")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, px(5)))
        for title, items in ((tr("Favoriter"), self.favorites), (tr("Senaste"), self.recent_items)):
            button = ttk.Button(bar, text=title + " ▾", style="Compact.TButton", width=1)
            button.configure(command=lambda b=button, source=items: self.shortcut_menu(b, source))
            button.pack(side="left", expand=True, fill="x", padx=px(2))
        self.hidden_bar = ttk.Frame(sidebar, style="Sidebar.TFrame")
        self.hidden_label = ttk.Button(self.hidden_bar, style="Compact.TButton", width=1,
                                       command=lambda: self.query.set(""))
        self.hidden_label.pack(side="left", fill="x", expand=True)
        ttk.Button(self.hidden_bar, text=tr("Avmarkera alla"), style="Compact.TButton",
                   command=self.clear_host_selection).pack(side="right")

    def update_hidden_selection(self, tab):
        if tab == "hosts" and self.hidden_hosts:
            self.hidden_label.configure(text=tr("Visa {0} dolda", len(self.hidden_hosts)))
            self.hidden_bar.grid(row=4, column=0, sticky="ew", pady=px(4))
        else:
            self.hidden_bar.grid_remove()

    def clear_host_selection(self):
        self.hidden_hosts = ()
        self.host_list.selection_set(())
        self.update_breadcrumb()

    def shortcut_menu(self, button, source):
        tab = self.sidebar_tab
        if tab == "hosts":
            lookup = {key: key for key in self.hosts}
        elif tab == "books":
            lookup = {str(book): book for book in self.books}
        else:
            lookup = {action.title: i for i, action in enumerate(self.quick_actions)}
        keys = [key for key in source[tab] if key in lookup]
        menu = context_menu(button)
        for key in keys:
            item = lookup[key]
            label = item.name if tab == "books" else key
            if tab == "books" and sum(b.name == label for b in self.books) > 1:
                label = key
            menu.add_command(label=label, icon={"hosts": "terminal", "books": "book", "quick_actions": "bolt"}[tab],
                             command=lambda i=item: self.terminal(i) if tab == "hosts" else open_item(self, tab, i))
        if not keys:
            label = tr("Högerklicka i listan för att lägga till favoriter.") if source is self.favorites else tr("Inga senast använda objekt.")
            menu.add_command(label=label, state="disabled", command=None)
        return popup_menu(menu, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
