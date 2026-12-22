"""The quick actions list, their workspace view and running them."""
from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, ttk

from i18n import tr
from form_fields import input_field, scroll_area
from run_review import risk_name
import categories
import dialogs
import item_icons
from assign_dialog import AssignDialog
from assignments import describe as describe_targets, resolve as resolve_targets
from quick_action_dialog import QuickActionDialog
from quick_actions import QuickAction, load_actions, save_actions
from server_pills import ServerPills
from ssh_core import route
from command_cards import CODE_COLORS, highlight, language_of
from theme import (
    ACCENT_TEXT, CODE_TEXT, DIM, ERROR_TEXT, FONT, MONO, MUTED, ON_ACCENT, SELECTED, SELECT_TEXT, TITLE_FONT, WELL, px,
)
from ui_actions import Tooltip, TreeFit, TreeHover, bind_row_menu, copy_name, fit_label


class QuickActionsMixin:
    """The quick actions list, their workspace view and running them. Mixed into App; uses its state through self."""

    def build_quick_list(self, sidebar):
        self.quick_list = self.tree(sidebar, (), (tr("Åtgärd"),), height=5, row=3, sidebar_style="Books.Treeview")
        self.quick_list.bind("<<TreeviewSelect>>", self.open_quick_row)
        self.quick_list.bind("<ButtonRelease-1>", self.open_quick_row)
        bind_row_menu(self.quick_list, self.quick_menu)
        TreeHover(self.quick_list)
        self.quick_fit = TreeFit(
            self.quick_list, lambda iid: self.quick_actions[int(iid)].title if int(iid) < len(self.quick_actions) else None,
            font_name=FONT,
        )
        return self.quick_list.master

    def build_quick_workspace(self, workspace):
        self.quick_header = ttk.Frame(workspace, style="Page.TFrame")
        self.quick_header.columnconfigure(0, weight=1)
        self.quick_eyebrow = ttk.Label(self.quick_header, text=tr("SNABBÅTGÄRD"), style="Eyebrow.TLabel")
        self.quick_eyebrow.grid(row=0, column=0, sticky="w")
        self.quick_title = ttk.Label(self.quick_header, style="Title.TLabel", width=1)
        self.quick_title.grid(row=1, column=0, sticky="ew", pady=(px(2), px(3)))
        self.quick_title_text = ""
        self.refresh_quick_title = fit_label(self.quick_title, TITLE_FONT, lambda: self.quick_title_text)
        target = ttk.Frame(self.quick_header, style="Page.TFrame")
        target.grid(row=2, column=0, sticky="ew")
        self.quick_target_icon = ttk.Label(target, style="PageIcon.TLabel")
        self.quick_target_icon.pack(side="left")
        self.quick_summary = ttk.Label(target, style="Context.TLabel")
        self.quick_summary.pack(side="left")
        self.quick_pick_hosts = ttk.Button(
            target, text=tr("Välj servrar…"), command=self.pick_sidebar_hosts, style="Ghost.TButton", compound="left",
            image=self.button_icon("server", MUTED),
        )
        Tooltip(self.quick_pick_hosts, tr("Visa serverlistan och markera servrarna som åtgärden ska köras mot."))
        self.quick_assign = ttk.Button(
            target, text=tr("Tilldela servrar…"), style="Ghost.TButton", compound="left",
            image=self.button_icon("server", MUTED),
            command=lambda: self.quick_index is not None and self.assign_quick_targets(self.quick_index),
        )
        self.quick_assign.pack(side="left", padx=(px(8), 0))
        Tooltip(self.quick_assign, tr("Välj fasta servrar eller mappar för den här åtgärden."))
        controls = ttk.Frame(self.quick_header, style="Page.TFrame")
        controls.grid(row=0, column=1, rowspan=3, sticky="ne", padx=(px(12), 0), pady=(px(6), 0))
        # Shown in place of Kör åtgärd while a run is going on.
        self.quick_stop = ttk.Button(
            controls, text=tr("Stoppa efter pågående server"), command=self.request_stop,
            state="disabled", style="Compact.Danger.TButton",
            image=self.button_icon("stop", ERROR_TEXT), compound="left",
        )
        Tooltip(self.quick_stop, tr("Stoppa kön efter pågående server."))
        self.run_quick_button = ttk.Button(
            controls, text=tr("Kör åtgärd"), command=self.run_quick_action, style="Compact.Primary.TButton",
            image=self.button_icon("play", ON_ACCENT), compound="left",
        )
        self.run_quick_button.pack(side="left")
        self.quick_panel = ttk.Frame(self.controls_tab, style="Page.TFrame")
        # Servers for this run: the action's own servers or those marked in the sidebar.
        # Switching one off lasts for one run at a time.
        self.quick_targets = ttk.Frame(self.quick_panel, style="Page.TFrame")
        self.quick_targets.pack(fill="x", padx=px(2), pady=(px(8), 0))
        self.quick_pills = None
        self.quick_excluded = set()
        body = scroll_area(self.quick_panel)
        self.quick_canvas = body.master
        self.quick_form = ttk.Frame(body, style="Page.TFrame")
        self.quick_form.columnconfigure(0, weight=1)
        self.quick_form.pack(fill="x", padx=px(2), pady=px(8))
        # Read-only view of the script, so it is clear what runs on the servers.
        self.quick_code = ttk.Frame(body, style="Well.TFrame", padding=px(2))
        bar = ttk.Frame(self.quick_code, style="CardCode.TFrame")
        bar.pack(fill="x")
        ttk.Label(bar, text=tr("SKRIPT"), style="CodeCaption.TLabel").pack(side="left", padx=(px(12), 0), pady=(px(6), 0))
        self.quick_source = tk.Text(
            self.quick_code, height=1, width=1, wrap="word", font=MONO, state="disabled", background=WELL,
            foreground=CODE_TEXT, borderwidth=0, highlightthickness=0, padx=px(12), pady=px(6),
            selectbackground=SELECTED, selectforeground=SELECT_TEXT, inactiveselectbackground=SELECTED,
            cursor="xterm",
        )
        for tag, color in CODE_COLORS:
            self.quick_source.tag_configure(tag, foreground=color)
        self.quick_source.tag_raise("sel")
        scrollbar = ttk.Scrollbar(self.quick_code, orient="vertical", command=self.quick_source.yview)

        def update_scrollbar(first, last):
            # Only a script longer than the view gets a scrollbar.
            scrollbar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                if scrollbar.winfo_manager():
                    scrollbar.pack_forget()
            elif not scrollbar.winfo_manager():
                scrollbar.pack(side="right", fill="y", pady=px(3), before=self.quick_source)

        self.quick_source.configure(yscrollcommand=update_scrollbar)
        self.quick_source.pack(side="left", fill="both", expand=True)
        self.quick_empty = ttk.Label(body, style="Empty.TLabel", justify="left", wraplength=px(460))
        self.quick_fields = {}
        self.quick_index = None
        self.quick_workspace_visible = False

    def selected_quick_index(self):
        selected = self.quick_list.selection()
        return int(selected[0]) if selected else None

    def refresh_quick_actions(self, index, *, preserve_values=False):
        self.quick_list.delete(*self.quick_list.get_children())
        default_icon = self.icons.get("bolt", MUTED, pad=(0, max(6, px(6))))
        choice = self.category_filter.get()
        terms = self.search_terms("quick_actions")
        for number, action in enumerate(self.quick_actions):
            text = f"{action.title} {action.category} {action.source}".casefold()
            # The open action stays listed while searching, like the open workbook.
            if categories.matches(action.category, choice) and (number == index or all(term in text for term in terms)):
                image = default_icon if not item_icons.valid_icon(action.icon) else self.icons.get(
                    action.icon, item_icons.color_value(action.color, MUTED), pad=(0, max(6, px(6))))
                self.quick_list.insert("", "end", iid=str(number), text=action.title, image=image)
        if index is not None and self.quick_list.exists(str(index)):
            self.quick_list.selection_set(str(index))
            self.quick_list.focus(str(index))
        self.quick_fit.schedule()
        self.show_quick_action(preserve_values=preserve_values)
        self.update_sidebar_count()

    def open_quick_row(self, event=None):
        if self.sidebar_tab != "quick_actions":
            return
        if event is not None and event.type == tk.EventType.ButtonRelease and not self.quick_list.identify_row(event.y):
            return
        index = self.selected_quick_index()
        if event is None or event.type == tk.EventType.ButtonRelease or index != self.quick_index:
            if index != self.quick_index:
                self.show_quick_action()
            else:
                self.update_quick_summary()
            if index is not None:
                self.used("quick_actions", self.quick_actions[index].title)
            self.show_quick_workspace(True)
            self.tabs.select(self.controls_tab)

    def show_quick_workspace(self, visible):
        if self.quick_workspace_visible == visible:
            return
        self.quick_workspace_visible = visible
        if visible:
            self.show_context_hint()
            self.book_header.pack_forget()
            self.quick_header.pack(fill="x", pady=(0, px(10)), before=self.tabs.bar)
            self.commands.pack_forget()
            self.quick_panel.pack(fill="both", expand=True)
        else:
            self.quick_header.pack_forget()
            self.book_header.pack(fill="x", pady=(0, px(10)), before=self.tabs.bar)
            self.quick_panel.pack_forget()
            self.commands.pack(fill="both", expand=True)

    def show_quick_action(self, *, preserve_values=False):
        previous = {name: field.get() for name, field in self.quick_fields.items()} if preserve_values else {}
        for widget in self.quick_form.winfo_children():
            widget.destroy()
        self.quick_fields.clear()
        self.quick_canvas.yview_moveto(0)
        if self.selected_quick_index() != self.quick_index or not preserve_values:
            self.quick_excluded = set()  # Switching off servers only lasts for the action on screen.
            self.quick_pills_key = None  # The pills share the set, so they are built again.
        self.quick_index = self.selected_quick_index()
        action = self.quick_actions[self.quick_index] if self.quick_index is not None else None
        self.run_quick_button.configure(state="normal" if action and not self.busy else "disabled")
        self.quick_title_text = action.title if action else tr("Ingen snabbåtgärd vald")
        self.quick_title.configure(style="Title.TLabel" if action else "TitleEmpty.TLabel")
        self.refresh_quick_title()
        eyebrow = tr("SNABBÅTGÄRD") + (f" · {action.category.upper()}" if action and action.category else "")
        if action and action.risk:
            eyebrow += " · " + risk_name(action.risk).upper()
        self.quick_eyebrow.configure(text=eyebrow)
        if action is None:
            self.quick_summary.configure(text="")
            self.quick_target_icon.configure(image="")
            for button in (self.quick_pick_hosts, self.quick_assign):
                button.pack_forget()
            self.show_quick_pills(None)
            self.quick_code.pack_forget()
            self.quick_form.pack_forget()
            self.quick_empty.configure(text=tr("Välj en snabbåtgärd i listan till vänster, skapa en ny med + "
                                            "eller importera färdiga åtgärder från en fil."))
            self.quick_empty.pack(anchor="nw", padx=px(2), pady=px(16))
            return
        self.quick_empty.pack_forget()
        if not self.quick_assign.winfo_manager():
            self.quick_assign.pack(side="left", padx=(px(8), 0))
        if not self.quick_form.winfo_manager():
            self.quick_form.pack(fill="x", padx=px(2), pady=px(8))
        for row, parameter in enumerate(action.parameters):
            name, label = parameter.name, parameter.label
            if not parameter.required:
                label += tr(" (valfritt)")
            calendar_kind = parameter.calendar_kind
            if calendar_kind == "date":
                label += tr(" (ÅÅÅÅ-MM-DD)")
            elif calendar_kind == "datetime":
                label += tr(" (ÅÅÅÅ-MM-DD TT:MM:SS)")
            ttk.Label(self.quick_form, text=label, style="PageField.TLabel").grid(row=2 * row, column=0, sticky="w")
            field = self.quick_fields[name] = tk.StringVar(value=previous.get(name, ""))
            entry = input_field(self.quick_form, 2 * row + 1, parameter, field, self.password_field_buttons)
            entry.bind("<Control-Return>", lambda _: self.run_quick_action() or "break")
            if isinstance(entry, ttk.Entry) and not isinstance(entry, ttk.Combobox):
                entry.bind("<Return>", lambda e: e.widget.tk_focusNext().focus_set() or "break")
        if not action.parameters:
            ttk.Label(self.quick_form, text=tr("Åtgärden har inga fält att fylla i. Kontrollera servrarna och skriptet "
                                            "och välj Kör åtgärd."), style="Path.TLabel").grid(row=0, column=0, sticky="w")
        self.show_quick_source(action)
        self.update_quick_summary()

    def password_field_buttons(self, row, field, entry):
        def generate():
            field.set(self.password_options.generate())
            entry.configure(show="•")
            reveal.configure(text=tr("Visa lösenord"))

        def toggle_visibility():
            masked = bool(entry.cget("show"))
            entry.configure(show="" if masked else "•")
            reveal.configure(text=tr("Dölj lösenord") if masked else tr("Visa lösenord"))

        def add_button(column, icon, color, title, command):
            button = ttk.Button(self.quick_form, text=title, image=self.icons.get(icon, color),
                                compound="image", style="Ghost.TButton", command=command)
            button.grid(row=row, column=column, padx=(px(4), 0), pady=(px(4), px(12)))
            Tooltip(button, lambda: button.cget("text"))
            return button

        add_button(1, "key", ACCENT_TEXT, tr("Generera lösenord"), generate)
        reveal = add_button(2, "eye", MUTED, tr("Visa lösenord"), toggle_visibility)

    def show_quick_source(self, action):
        try:
            check = action.check()
            source, language = check.source, language_of(check)
            if check.selectors:
                source = "#@ " + " @ ".join(check.selectors) + "\n" + source
        except ValueError:
            source, language = action.source, "shell"
        self.quick_source.configure(state="normal")
        self.quick_source.delete("1.0", "end")
        self.quick_source.insert("1.0", source.rstrip("\n"))
        highlight(self.quick_source, source, language)
        self.quick_source.configure(height=min(14, max(1, len(source.rstrip("\n").splitlines()))), state="disabled")
        if not self.quick_code.winfo_manager():
            self.quick_code.pack(fill="x", padx=px(2), pady=(px(4), px(8)))

    def update_quick_summary(self):
        if self.quick_index is None or self.quick_index >= len(self.quick_actions):
            return
        action = self.quick_actions[self.quick_index]
        sidebar = False
        if action.targets:
            label = describe_targets(action.targets, self.host_rows, limit=3)
        elif action.source.startswith("#@"):
            label = tr("Alla servrar som matchar värdregeln")
        else:
            sidebar = True
            count = len(self.selected_hosts())
            label = (tr("Ingen server markerad i serverlistan") if not count else
                     tr("1 server markerad i serverlistan") if count == 1 else tr("{0} servrar markerade i serverlistan", count))
        self.quick_summary.configure(text=label, style="ContextStrong.TLabel" if not sidebar or self.selected_hosts()
                                     else "Context.TLabel")
        self.quick_target_icon.configure(image=self.icons.get(
            "server", ACCENT_TEXT if not sidebar or self.selected_hosts() else DIM, pad=(0, max(6, px(6)))))
        # Servers come from the sidebar: offer to show the server list when another tab is open.
        if sidebar and self.sidebar_tab != "hosts":
            if not self.quick_pick_hosts.winfo_manager():
                self.quick_pick_hosts.pack(side="left", padx=(px(8), 0), before=self.quick_assign)
        elif self.quick_pick_hosts.winfo_manager():
            self.quick_pick_hosts.pack_forget()
        self.show_quick_pills(action)

    def quick_candidates(self, action, check=None):
        """(servers for the action, whether they come from its own setup rather than the sidebar)."""
        check = check or action.check()
        if action.targets:
            candidates, own = resolve_targets(action.targets, self.hosts, self.host_rows), True
        elif check.selectors:
            candidates, own = list(self.hosts), True
        else:
            candidates, own = self.selected_hosts(), False
        return [host_id for host_id in candidates if check.matches(host_id)], own

    def show_quick_pills(self, action):
        """Pills for the servers of the next run, also when they are the ones marked in the sidebar.

        The sidebar may show another tab, so the pills are where the servers can be seen and switched off.
        """
        try:
            servers, _own = self.quick_candidates(action) if action else ([], False)
        except ValueError:
            servers = []
        # The tree rows may not be built yet while the app starts.
        servers = [host_id for host_id in servers if host_id in self.host_rows]
        rows = sorted(servers, key=lambda host_id: self.host_rows[host_id].name.casefold())
        key = (self.quick_index, tuple(rows), tuple(self.host_rows[host_id].invalid_route for host_id in rows))
        if self.quick_pills is not None and key == getattr(self, "quick_pills_key", None):
            return
        self.quick_pills_key = key
        if self.quick_pills is not None:
            self.quick_pills.destroy()
            self.quick_pills = None
        if not rows:
            self.quick_targets.configure(height=1)
            self.quick_pills_changed()
            return
        self.quick_excluded &= set(rows)
        self.quick_pills = ServerPills(
            self.quick_targets,
            [(host_id, self.host_rows[host_id].name, not self.host_rows[host_id].invalid_route) for host_id in rows],
            self.quick_excluded, self.quick_pills_changed,
            collapsed=self.pills_collapsed, on_toggle=self.set_pills_collapsed,
        )
        self.quick_pills.pack(fill="x", pady=(0, px(4)))
        self.quick_pills_changed()

    def quick_pills_changed(self):
        chosen = self.quick_pills.chosen() if self.quick_pills else True
        state = "normal" if chosen and not self.busy and self.quick_index is not None else "disabled"
        self.run_quick_button.configure(state=state)

    def quick_menu(self, menu, iid):
        index = int(iid)
        self.favorite_command(menu, "quick_actions", self.quick_actions[index].title)
        menu.add_command(
            label=tr("Kör åtgärd"), command=self.run_quick_action, icon="run", shortcut="Ctrl+R",
            state="disabled" if self.busy else "normal",
        )
        menu.add_command(label=tr("Tilldela servrar…"), command=lambda: self.assign_quick_targets(index), icon="server")
        menu.add_separator()
        menu.add_command(label=tr("Redigera…"), command=lambda: self.edit_quick_action(index), icon="edit", shortcut="Ctrl+E")
        menu.add_command(label=tr("Kategori…"), command=lambda: self.set_quick_category(index), icon="category")
        menu.add_command(label=tr("Exportera…"), command=lambda: self.export_quick_action(index), icon="copy")
        menu.add_separator()
        menu.add_command(
            label=tr("Ta bort"), command=lambda: self.remove_quick_action(index), icon="remove", shortcut="Delete")

    def save_quick_action(self, action, index):
        if any(other.title.casefold() == action.title.casefold() for i, other in enumerate(self.quick_actions) if i != index):
            raise ValueError(tr("Det finns redan en snabbåtgärd med det namnet."))
        actions = self.quick_actions.copy()
        preserve_values = index < len(actions)
        if preserve_values:
            actions[index] = action
        else:
            actions.append(action)
        save_actions(self.quick_actions_path, actions)
        if preserve_values:
            self.replace_shortcut("quick_actions", self.quick_actions[index].title, action.title)
        self.quick_actions = actions
        self.refresh_quick_actions(index, preserve_values=preserve_values and index == self.quick_index)

    def new_quick_action(self):
        index = len(self.quick_actions)
        QuickActionDialog(self.root, QuickAction("", ""), lambda action: self.save_quick_action(action, index))

    def edit_quick_action(self, index):
        action = self.quick_actions[index]
        QuickActionDialog(self.root, action, lambda updated: self.save_quick_action(updated, index))

    def remove_quick_action(self, index):
        action = self.quick_actions[index]
        if dialogs.askyesno(tr("Ta bort snabbåtgärd"), tr("Ta bort {0}?", action.title), parent=self.root):
            actions = self.quick_actions[:index] + self.quick_actions[index + 1:]
            save_actions(self.quick_actions_path, actions)
            self.replace_shortcut("quick_actions", action.title)
            self.quick_actions = actions
            self.refresh_quick_actions(min(index, len(actions) - 1))

    def import_quick_actions(self):
        path = filedialog.askopenfilename(
            parent=self.root, title=tr("Importera snabbåtgärder"), filetypes=[(tr("Snabbåtgärder"), "*.json")],
        )
        if not path:
            return
        incoming = load_actions(Path(path))
        if not incoming:
            raise ValueError(tr("Filen innehåller inga snabbåtgärder."))
        actions = self.quick_actions.copy()
        for action in incoming:
            action.check()
            # Server assignments refer to this machine's servers, so imported actions start without them.
            name = copy_name(action.title, [item.title for item in actions]).replace(" kopia", " (importerad)") \
                if any(item.title.casefold() == action.title.casefold() for item in actions) else action.title
            actions.append(replace(action, title=name, targets=()))
        save_actions(self.quick_actions_path, actions)
        self.quick_actions = actions
        self.refresh_quick_actions(len(actions) - 1)
        self.status.set(tr("Importerade {0} snabbåtgärder. Tilldela servrar innan du kör dem.", len(incoming)))

    def export_quick_action(self, index):
        action = self.quick_actions[index]
        path = filedialog.asksaveasfilename(
            parent=self.root, title=tr("Exportera snabbåtgärd"), initialfile=f"{action.title}.json",
            defaultextension=".json", filetypes=[(tr("Snabbåtgärder"), "*.json")],
        )
        if path:
            # Exported without server assignments: they only make sense on this machine.
            save_actions(Path(path), [replace(action, targets=())])
            self.status.set(tr("Exporterade {0}.", action.title))

    def assign_quick_targets(self, index):
        action = self.quick_actions[index]
        check = action.check()
        fallback = tr("alla servrar som matchar värdregeln används") if check.selectors else tr("valda servrar i sidopanelen används")
        AssignDialog(
            self, tr("Servrar för snabbåtgärden"),
            tr("{0}\nEn värdregel (#@) i skriptet filtrerar urvalet.", action.title),
            action.targets, lambda targets: self.save_quick_action(replace(action, targets=targets), index),
            fallback=fallback,
        )

    def quick_inputs(self, action):
        values = {
            parameter.name: parameter.normalize(self.quick_fields[parameter.name].get())
            for parameter in action.parameters
        }
        check = action.bind_values(action.check(), values)
        fields = "\n".join(
            f"{p.label}: {'••••••' if p.is_password else values[p.name]}" for p in action.parameters
        )
        secrets = tuple(values[p.name] for p in action.parameters if p.is_password and values[p.name])
        return check, fields, secrets

    def run_quick_action(self):
        index = self.selected_quick_index()
        if self.busy or index is None:
            return
        if index != self.quick_index:
            self.show_quick_action()
        action = self.quick_actions[index]
        check, filled, secrets = self.quick_inputs(action)
        matches, own = self.quick_candidates(action, check)
        if not own and not self.selected_hosts():
            raise ValueError(tr("Tilldela servrar till åtgärden eller markera dem i serverlistan."))
        left_out = sorted(host_id for host_id in matches if host_id in self.quick_excluded)
        matches = [host_id for host_id in matches if host_id not in left_out]
        if not matches and left_out:
            raise ValueError(tr("Alla servrar är avmarkerade. Markera minst en server under Kör mot."))
        # A server whose jump host chain is broken cannot be reached; skip it instead of
        # stopping the whole action.
        skipped = [host_id for host_id in matches if self.host_rows[host_id].invalid_route]
        matches = [host_id for host_id in matches if host_id not in skipped]
        if not matches:
            raise ValueError(tr("Åtgärden har inga matchande servrar. Kontrollera tilldelningen och värdregeln."))
        plan = [(None, check, host_id, route(self.effective_hosts, host_id)) for host_id in matches]
        detail = self.hidden_notice(plan)
        if filled:
            detail = f"{filled}\n\n{detail}"
        if left_out:
            detail += tr("\n\nAvmarkerade för den här körningen:\n") + "\n".join(left_out[:10]) + (
                "\n…" if len(left_out) > 10 else "")
        if skipped:
            detail += tr("\n\nHoppas över (ogiltig väg via hoppserver):\n") + "\n".join(sorted(skipped)[:10])
        if dialogs.askyesno(
            tr("Bekräfta snabbåtgärd"), detail, parent=self.root, plan=plan, risks={action.title: action.risk},
        ):
            self.start_run(plan, {}, action=action.title, empty_is_no_match=action.empty_is_no_match,
                           title=action.title,
                           sensitive_values=secrets, quick_action=action)

    def set_quick_category(self, index):
        action = self.quick_actions[index]
        name = categories.ask_category(
            self.root, tr("Snabbåtgärd: {0}", action.title), action.category, self.all_categories(),
        )
        if name is None:
            return
        self.save_quick_action(replace(action, category=name), index)
        self.category_changed()
        self.status.set(tr("{0} har kategorin {1}.", action.title, name) if name else tr("{0} har ingen kategori.", action.title))
