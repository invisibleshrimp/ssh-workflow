"""Server, folder and password dialogs, profile import and removal."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, ttk

from i18n import tr
import dialogs
from host_tree import effective_host, folder_iid, host_folder, server_rows
from item_icons import IconField
from ssh_core import FolderAuth, Host, import_hosts, route
from ssh_session import ConnectionCancelled
from theme import SURFACE, center_window, native_window, px
from ui_actions import MenuCombobox, add_placeholder, ask_ssh_prompt, copy_name


class HostDialogsMixin:
    """Server, folder and password dialogs, profile import and removal. Mixed into App; uses its state through self."""

    def import_profiles(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[(tr("Värdkonfiguration"), "*.json *.jsonc")])
        if not path:
            return
        incoming, password_count, folders = import_hosts(Path(path), with_folders=True)
        common = set(incoming) & set(self.hosts)
        if common and not dialogs.askyesno(
            tr("Uppdatera befintliga profiler"), tr("Ersätt {0} profiler med samma ID?", len(common)), parent=self.root
        ):
            return
        hosts = self.hosts | incoming
        for host_id in incoming:
            route(hosts, host_id)
        self.update_settings(hosts, self.books, self.folders | folders)
        self.refresh_hosts()
        self.show_sidebar_tab("hosts")
        status = tr("Importerade {0} värdprofiler", len(incoming))
        if folders:
            status += f" och {len(folders)} mappar"
        status += "."
        if password_count:
            status += tr(" Hoppade över {0} lösenordsfält.", password_count)
        self.status.set(status)

    def edit_folder(self, location=None, *, clone=False):
        creating = location is None or clone
        selected = self.host_list.selection()
        defaults = self.host_rows[selected[0]] if len(selected) == 1 else None
        if defaults and defaults.folder:
            parent = defaults.folder
        elif len(selected) == 1 and selected[0] in self.hosts:
            parent = (selected[0], "")
        else:
            parent = ("", "")

        folder_name = location[1].rsplit("/", 1)[-1] if location else ""
        if clone:
            parent = (location[0], location[1].rpartition("/")[0])
            siblings = (
                row.name for row in self.host_rows.values()
                if row.folder and (row.folder[0], row.folder[1].rpartition("/")[0]) == parent
            )
            folder_name = copy_name(folder_name, siblings)
        dialog = tk.Toplevel(self.root, background=SURFACE)
        native_window(dialog)
        dialog.withdraw()
        dialog.title(tr("Ny mapp") if creating else tr("Redigera mapp"))
        dialog.transient(self.root)
        form = ttk.Frame(dialog, padding=20)
        form.pack(fill="both", expand=True)
        ttk.Label(form, text=tr("Mappnamn")).grid(row=0, column=0, sticky="w", pady=5)
        name = tk.StringVar(dialog, value=folder_name)
        entry = ttk.Entry(form, textvariable=name, width=48)
        entry.grid(row=0, column=1, padx=(10, 0), sticky="ew")

        destinations = {tr("Roten"): ("", "")}
        destinations.update(
            (tr("Server · {0}", host), (host, "")) for host in sorted(self.hosts, key=str.casefold)
        )
        for row in self.host_rows.values():
            if row.folder:
                anchor, path = row.folder
                label = tr("Mapp · {0} / {1}", anchor, path) if anchor else tr("Mapp · {0}", path)
                destinations[label] = row.folder
        destination = tk.StringVar(dialog)
        if creating:
            ttk.Label(form, text=tr("Placering")).grid(row=1, column=0, sticky="w", pady=5)
            MenuCombobox(
                form, textvariable=destination, state="readonly", values=list(destinations), width=44
            ).grid(row=1, column=1, padx=(10, 0), sticky="ew")
            destination.set(next((label for label, item in destinations.items() if item == parent), tr("Roten")))

        auth = self.folder_auth.get(location, FolderAuth())
        user = tk.StringVar(dialog, value=auth.user)
        identity = tk.StringVar(dialog, value=auth.identity)
        enabled = tk.BooleanVar(dialog, value=auth.enabled)
        override = tk.BooleanVar(dialog, value=auth.override)

        ttk.Separator(form).grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 8))
        ttk.Label(form, text=tr("Användarnamn")).grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(form, textvariable=user, width=48).grid(row=3, column=1, padx=(10, 0), sticky="ew")
        ttk.Label(form, text=tr("SSH-nyckelfil")).grid(row=4, column=0, sticky="w", pady=5)
        ttk.Entry(form, textvariable=identity, width=48).grid(row=4, column=1, padx=(10, 0), sticky="ew")

        def choose_key():
            path = filedialog.askopenfilename(parent=dialog, title=tr("Välj privat SSH-nyckelfil"))
            if path:
                identity.set(path)

        ttk.Button(form, text=tr("Bläddra…"), command=choose_key).grid(row=4, column=2, padx=(8, 0))
        inherit_box = ttk.Checkbutton(form, text=tr("Använd för underliggande servrar"), variable=enabled)
        inherit_box.grid(row=5, column=1, columnspan=2, sticky="w", padx=(10, 0), pady=(8, 3))
        override_box = ttk.Checkbutton(
            form, text=tr("Använd även när servern har egna uppgifter"), variable=override
        )
        override_box.grid(row=6, column=1, columnspan=2, sticky="w", padx=(10, 0))

        def update_override():
            override_box.state(["!disabled"] if enabled.get() else ["disabled"])

        inherit_box.configure(command=update_override)
        update_override()

        def save():
            folder_name = name.get().strip()
            if not folder_name or "/" in folder_name or any(ord(char) < 32 for char in folder_name):
                dialogs.showerror(tr("Ogiltigt mappnamn"), tr("Ange ett mappnamn utan snedstreck."), parent=dialog)
                return
            if creating:
                anchor, base = destinations[destination.get()]
            else:
                anchor, old_path = location
                base = old_path.rpartition("/")[0]
            path = f"{base}/{folder_name}" if base else folder_name
            new = (anchor, path)
            try:
                if (creating or new != location) and folder_iid(*new) in self.host_rows:
                    raise ValueError(tr("Det finns redan en mapp med det namnet här."))
                auth = FolderAuth(user.get().strip(), identity.get().strip(), enabled.get(), override.get())
                self.save_folder(None if creating else location, new, auth)
                self.apply_item_icon(("folder", *new), icon_field.value)
                self.refresh_hosts()
                iid = folder_iid(*new)
                self.host_list.selection_set(iid)
                self.host_list.see(iid)
                self.status.set(tr("Mappen {0} sparades.", folder_name))
                dialog.destroy()
            except (OSError, ValueError) as error:
                dialogs.showerror(tr("Kunde inte spara mappen"), str(error), parent=dialog)

        ttk.Label(form, text=tr("Ikon")).grid(row=7, column=0, sticky="w", pady=(px(10), 0))
        source_icon = self.item_icons.get(("folder", *location)) if location else None
        icon_field = IconField(form, tr("Mapp: {0}", folder_name or 'ny'), source_icon, "folder")
        icon_field.grid(row=7, column=1, sticky="w", padx=(10, 0), pady=(px(10), 0))
        if clone and source_icon:
            icon_field.value = source_icon  # A copy starts with the original's icon.
        name_error = ttk.Label(form, style="FieldError.TLabel")
        name_error.grid(row=1 if not creating else 9, column=1, columnspan=2, sticky="w", padx=(10, 0))
        footer = ttk.Frame(form)
        footer.grid(row=10, column=1, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(footer, text=tr("Avbryt"), command=dialog.destroy).pack(side="left", padx=(0, px(6)))
        save_button = ttk.Button(footer, text=tr("Spara"), command=save, style="Primary.TButton")
        save_button.pack(side="left")

        def check_name(*_):
            text = name.get().strip()
            problem = ""
            if "/" in text:
                problem = tr("Mappnamnet kan inte innehålla snedstreck.")
            elif any(ord(char) < 32 for char in text):
                problem = tr("Mappnamnet innehåller ogiltiga tecken.")
            entry.configure(style="Invalid.TEntry" if problem else "TEntry")
            name_error.configure(text=problem)
            name_error.grid() if problem else name_error.grid_remove()
            save_button.state(["disabled"] if problem or not text else ["!disabled"])

        name.trace_add("write", check_name)
        check_name()
        entry.bind("<Return>", lambda _event: save())
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        center_window(dialog, self.root)
        dialog.grab_set()
        entry.focus_set()
        entry.selection_range(0, "end")

    def save_folder(self, location, new, auth):
        hosts = self.hosts
        folders = self.folders | {new}
        rules = self.folder_auth.copy()
        if location is not None and location != new:
            anchor, old_path = location
            new_path = new[1]

            def moved(path):
                return new_path + path[len(old_path):] if path == old_path or path.startswith(old_path + "/") else path

            folders = {(owner, moved(path) if owner == anchor else path) for owner, path in self.folders} | {new}
            rules = {
                (owner, moved(path) if owner == anchor else path): rule
                for (owner, path), rule in self.folder_auth.items()
            }
            hosts = self.hosts.copy()
            for host in self.hosts.values():
                if host.jump == anchor:
                    previous = host_folder(host)
                    path = moved(previous)
                    if path != previous:
                        hosts[host.id] = replace(host, folder=path)
        if auth == FolderAuth():
            rules.pop(new, None)
        else:
            rules[new] = auth
        assignments = self.assignments
        order = self.order
        if location is not None and location != new:
            assignments = assignments.folder_moved(location[0], location[1], new[1])
            old_anchor, old_path = location

            def moved_key(key):
                if key[0] == "folder" and key[1] == old_anchor and (key[2] == old_path or key[2].startswith(old_path + "/")):
                    return ("folder", new[0], new[1] + key[2][len(old_path):])
                return key

            order = [moved_key(key) for key in order]
            # A renamed or moved folder keeps its chosen icon.
            icon_choices = {moved_key(key): value for key, value in self.item_icons.items()}
        else:
            icon_choices = None
        self.update_settings(hosts, self.books, folders, rules, assignments, order, item_icon_choices=icon_choices)

    def remove_selected(self):
        selection = self.host_list.selection()
        folders = [iid for iid in selection if iid not in self.hosts]
        if not folders:
            self.remove_hosts()
            return
        if len(selection) != 1:
            raise ValueError(tr("Välj en tom mapp eller markera enbart servrar."))
        iid = folders[0]
        if self.host_list.get_children(iid):
            raise ValueError(tr("Mappen behöver vara tom. Flytta först servrarna och ta bort undermapparna."))
        if dialogs.askyesno(
            tr("Ta bort mapp"), tr("Ta bort mappen {0}?", self.host_rows[iid].name), parent=self.root
        ):
            self.update_settings(self.hosts, self.books, self.folders - {self.host_rows[iid].folder})
            self.refresh_hosts()
            self.status.set(tr("Mappen togs bort."))

    def remove_hosts(self):
        if self.busy:
            raise ValueError(tr("Avsluta den pågående testkörningen innan du tar bort servrar."))
        selected = set(self.selected_hosts())
        if not selected:
            raise ValueError(tr("Välj minst en server."))
        hosts = {key: host for key, host in self.hosts.items() if key not in selected}
        dependents = [host.id for host in hosts.values() if host.jump in selected]
        if dependents:
            examples = "\n".join(dependents[:8])
            raise ValueError(tr("Välj en annan hoppserver för de beroende profilerna eller ta bort dem samtidigt.\n\n{0}", examples))
        if dialogs.askyesno(
            tr("Ta bort servrar"),
            tr("Ta bort {0} serverprofiler och deras eventuella sparade lösenord?", len(selected)),
            parent=self.root,
        ):
            self.update_settings(hosts, self.books)
            self.refresh_hosts()
            self.status.set(tr("Tog bort {0} serverprofiler.", len(selected)))

    def edit_password(self, host_id=None, *, parent=None, on_close=None):
        """Save, change or remove a server's SSH password; from the server dialog with ``parent``."""
        if host_id is None:
            selection = self.selected_hosts()
            if len(selection) != 1:
                raise ValueError(tr("Välj en server för att hantera dess lösenord."))
            host_id = selection[0]
        host = self.effective_hosts[host_id]
        saved = self.credentials.read(host, exists_only=True)
        owner = parent or self.root
        dialog = tk.Toplevel(owner, background=SURFACE)
        native_window(dialog)
        dialog.withdraw()
        dialog.title(tr("SSH-lösenord"))
        dialog.transient(owner)
        form = ttk.Frame(dialog, padding=px(20))
        form.pack(fill="both", expand=True)
        ttk.Label(form, text=host.id, style="DialogTitle.TLabel").pack(anchor="w")
        if host.user:
            ttk.Label(form, text=tr("Inloggning som {0}", host.user), style="Muted.TLabel").pack(anchor="w")
        message = tr("Lösenord finns sparat i Windows.") if saved else tr("Ange ett lösenord att spara i Windows.")
        ttk.Label(form, text=message, style="Hint.TLabel").pack(anchor="w", pady=(px(4), px(8)))
        password = ttk.Entry(form, show="•", width=42)
        password.pack(fill="x")
        row = ttk.Frame(form)
        row.pack(fill="x", pady=(px(14), 0))

        def close():
            password.delete(0, "end")
            dialog.destroy()

        def closed(event):
            if event.widget is dialog:
                if parent is not None and parent.winfo_exists():
                    parent.grab_set()  # The server dialog is modal again.
                if on_close is not None:
                    on_close()

        dialog.bind("<Destroy>", closed, add="+")

        def save():
            try:
                self.credentials.save(host, password.get())
            except (OSError, ValueError) as error:
                dialogs.showerror(tr("Kunde inte spara lösenordet"), str(error), parent=dialog)
                return
            close()
            self.status.set(tr("Lösenord sparat för {0}.", host.id))

        def remove():
            if dialogs.askyesno(
                tr("Ta bort sparat lösenord"), tr("Ta bort lösenordet för {0} från Windows?", host.id), parent=dialog
            ):
                try:
                    self.credentials.remove(host)
                except OSError as error:
                    dialogs.showerror(tr("Kunde inte ta bort lösenordet"), str(error), parent=dialog)
                    return
                close()
                self.status.set(tr("Lösenord borttaget för {0}.", host.id))

        ttk.Button(row, text=tr("Spara"), command=save, style="Primary.TButton").pack(side="right")
        ttk.Button(row, text=tr("Avbryt"), command=close).pack(side="right", padx=(0, px(6)))
        if saved:
            ttk.Button(row, text=tr("Ta bort sparat lösenord"), command=remove).pack(side="left")
        password.bind("<Return>", lambda _event: save())
        dialog.bind("<Escape>", lambda _event: close())
        center_window(dialog, owner)
        dialog.grab_set()
        password.focus_set()

    def edit_selected(self):
        selected = self.host_list.selection()
        if len(selected) != 1:
            raise ValueError(tr("Välj en server eller mapp att redigera."))
        iid = selected[0]
        if iid in self.hosts:
            self.edit_host(self.hosts[iid])
        else:
            self.edit_folder(self.host_rows[iid].folder)

    def inherited_login(self, jump, folder):
        """What a server at (jump, folder) gets from its folders: field -> (value, folder path, override)."""
        parent = folder_iid(jump, folder) if folder else jump
        found = {}
        while parent and parent in self.host_rows and len(found) < 2:
            row = self.host_rows[parent]
            auth = self.folder_auth.get(row.folder) if row.folder else None
            if auth and auth.enabled:
                for field in ("user", "identity"):
                    value = getattr(auth, field)
                    if field not in found and value:
                        found[field] = (value, row.folder[1], auth.override)
            parent = row.parent
        return found

    def test_profile_connection(self, dialog, chain, password, update, finish):
        events = queue.Queue()
        cancelled = threading.Event()
        poll_job = None

        def progress(host, index, length):
            if cancelled.is_set():
                raise ConnectionCancelled()
            role = "hoppserver" if index < length else "server"
            events.put(("progress", f"{role} {index}/{length} · {host.id} ({host.address}:{host.port})"))

        def prompt(*details):
            done = threading.Event()
            answer = []
            events.put(("prompt", (details, done, answer)))
            while not done.wait(0.1):
                if cancelled.is_set():
                    raise ConnectionCancelled()
            return answer[0]

        def worker():
            try:
                self.ssh.test_connection(chain, prompt, progress, password=password)
            except ConnectionCancelled:
                result = tr("Anslutningstestet avbröts.")
            except ValueError as error:
                result = str(error)
            else:
                host = chain[-1]
                result = tr("Inloggningen lyckades för {0} ({1}:{2}).", host.id, host.address, host.port)
            events.put(("done", result))

        def poll():
            nonlocal poll_job
            poll_job = None
            while not cancelled.is_set():
                try:
                    event, data = events.get_nowait()
                except queue.Empty:
                    break
                if event == "done":
                    dialog.unbind("<Destroy>", close_binding)
                    finish(data)
                    return
                if event == "progress":
                    update(tr("Testar {0}", data))
                    continue
                if not self.terminal_prompt_lock.acquire(blocking=False):
                    events.put((event, data))
                    break
                details, done, answer = data
                value = None
                try:
                    value = ask_ssh_prompt(dialog, tr("Testa anslutning"), *details)
                finally:
                    self.terminal_prompt_lock.release()
                    answer.append(value)
                    done.set()
            if not cancelled.is_set():
                poll_job = dialog.after(70, poll)

        def closed(event):
            if event.widget is dialog:
                cancelled.set()
                if poll_job is not None:
                    dialog.after_cancel(poll_job)

        close_binding = dialog.bind("<Destroy>", closed, add="+")
        threading.Thread(target=worker, daemon=True).start()
        poll_job = dialog.after(70, poll)

    def edit_host(self, host, *, clone=False):
        creating = host is None or clone
        original_login = self.effective_hosts[host.id] if clone else None
        dialog = tk.Toplevel(self.root, background=SURFACE)
        native_window(dialog)
        dialog.withdraw()
        dialog.title(tr("Ny profil") if creating else tr("Redigera profil"))
        dialog.transient(self.root)
        form = ttk.Frame(dialog, padding=px(20))
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)
        selection = self.host_list.selection()
        selected = self.host_rows[selection[0]].folder if len(selection) == 1 else None
        initial_jump, initial_folder = (host.jump, host_folder(host)) if host else selected or ("", "")
        values = {}
        entries = {}
        touched = set()
        row = 0

        def section(title):
            nonlocal row
            ttk.Label(form, text=title, style="DialogSection.TLabel").grid(
                row=row, column=0, columnspan=3, sticky="w", pady=(px(14) if row else 0, px(4)))
            row += 1

        def field(name, label, initial, *, width=None, combo_values=None, show=None):
            nonlocal row
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", pady=px(3))
            variable = values[name] = tk.StringVar(dialog, value=initial)
            if combo_values is not None:
                entry = MenuCombobox(form, textvariable=variable, state="readonly", values=combo_values, width=46)
            else:
                entry = ttk.Entry(form, textvariable=variable, width=width or 49, show=show or "")
            entry.grid(row=row, column=1, padx=(px(10), 0), pady=px(3), sticky="w" if width else "ew")
            entries[name] = entry
            variable.trace_add("write", lambda *_: (touched.add(name), validate()))
            row += 1
            return entry

        # The profile name: a field for a new profile; for an existing one its name, which cannot change here.
        if creating:
            section("PROFIL")
            field("id", tr("Profilnamn"), copy_name(host.id, self.hosts) if clone else "")
        else:
            values["id"] = tk.StringVar(dialog, value=host.id)
            name = self.host_rows[host.id].name if host.id in self.host_rows else host.id
            ttk.Label(form, text=name, style="DialogName.TLabel").grid(row=row, column=0, columnspan=3, sticky="w")
            row += 1
            if name != host.id:
                ttk.Label(form, text=tr("Profil-ID: {0}", host.id), style="Hint.TLabel").grid(
                    row=row, column=0, columnspan=3, sticky="w", pady=(px(2), 0))
                row += 1
            row += 1

        section(tr("ANSLUTNING"))
        field("address", tr("Värdadress"), getattr(host, "address", ""))
        field("port", "Port", str(getattr(host, "port", 22)), width=8)
        field("jump", tr("Hoppserver"), initial_jump,
              combo_values=["", *(key for key in self.hosts if not host or creating or key != host.id)])

        section("INLOGGNING")
        user_entry = field("user", tr("Användare"), getattr(host, "user", ""))
        user_hint = ttk.Label(form, style="Hint.TLabel")
        user_hint.grid(row=row, column=1, sticky="w", padx=(px(10), 0))
        row += 1
        field("identity", tr("SSH-nyckelfil"), getattr(host, "identity", ""))
        identity_row = row - 1
        identity_hint = ttk.Label(form, style="Hint.TLabel")
        identity_hint.grid(row=row, column=1, sticky="w", padx=(px(10), 0))
        row += 1

        def choose_key():
            path = filedialog.askopenfilename(parent=dialog, title=tr("Välj privat SSH-nyckelfil"))
            if path:
                values["identity"].set(path)

        ttk.Button(form, text=tr("Bläddra…"), command=choose_key).grid(row=identity_row, column=2, padx=(px(8), 0),
                                                                     pady=px(3), sticky="ns")
        password_entry = None
        copy_password = tk.BooleanVar(dialog, value=False)
        if creating:
            ttk.Label(form, text=tr("Lösenord (valfritt)")).grid(row=row, column=0, sticky="w", pady=px(3))
            password_entry = ttk.Entry(form, show="•", width=49)
            password_entry.grid(row=row, column=1, padx=(px(10), 0), pady=px(3), sticky="ew")
            row += 1
            if original_login is not None and self.credentials.read(original_login, exists_only=True):
                ttk.Checkbutton(form, text=tr("Kopiera sparat lösenord"), variable=copy_password).grid(
                    row=row, column=1, padx=(px(10), 0), sticky="w")
                row += 1
        else:
            ttk.Label(form, text=tr("Lösenord")).grid(row=row, column=0, sticky="w", pady=px(3))
            password_row = ttk.Frame(form)
            password_row.grid(row=row, column=1, columnspan=2, padx=(px(10), 0), pady=px(3), sticky="w")
            saved_label = ttk.Label(password_row, style="Muted.TLabel")
            saved_label.pack(side="left")

            def show_saved():
                saved = self.credentials.read(self.effective_hosts[host.id], exists_only=True)
                saved_label.configure(text=tr("Sparat i Windows") if saved else tr("Inget sparat lösenord"))

            show_saved()
            ttk.Button(
                password_row, text=tr("Lösenord…"), style="Compact.TButton",
                command=lambda: self.edit_password(host.id, parent=dialog, on_close=show_saved),
            ).pack(side="left", padx=(px(10), 0))
            row += 1

        section("PLACERING OCH UTSEENDE")
        folder = tk.StringVar(dialog, value=initial_folder)
        ttk.Label(form, text=tr("Mapp")).grid(row=row, column=0, sticky="w", pady=px(3))
        folder_picker = MenuCombobox(form, textvariable=folder, state="readonly", width=46)
        folder_picker.grid(row=row, column=1, padx=(px(10), 0), pady=px(3), sticky="ew")
        row += 1
        ttk.Label(form, text=tr("Ikon")).grid(row=row, column=0, sticky="w", pady=(px(6), 0))
        source_icon = self.item_icons.get(("server", host.id)) if host else None
        icon_field = IconField(form, tr("Server: {0}", host.id if host else 'ny'), source_icon, "server")
        icon_field.grid(row=row, column=1, sticky="w", padx=(px(10), 0), pady=(px(6), 0))
        if clone and source_icon:
            icon_field.value = source_icon  # A copy starts with the original's icon.
        row += 1

        def update_folders(*_):
            jump = values["jump"].get()
            paths = {item.folder[1] for item in self.host_rows.values() if item.folder and item.folder[0] == jump}
            if host and jump == host.jump and initial_folder:
                paths.add(initial_folder)
            folder_picker.configure(values=["", *sorted(paths, key=str.casefold)])
            if folder.get() and folder.get() not in paths:
                folder.set("")

        values["jump"].trace_add("write", update_folders)
        update_folders()

        # What the folders give the server, shown in the empty field or under the server's own value.
        def inherited_hints(*_):
            found = self.inherited_login(values["jump"].get(), folder.get())
            for name, hint in (("user", user_hint), ("identity", identity_hint)):
                value, path, override = found.get(name, ("", "", False))
                own = values[name].get().strip()
                text = ""
                if value and own and override and own != value:
                    text = tr("Mappen {0} ersätter med {1}.", path, value)
                hint.configure(text=text)
                hint.grid() if text else hint.grid_remove()
            return found

        def placeholder(name):
            def text():
                value, path, _override = inherited_hints().get(name, ("", "", False))
                return tr("ärvs: {0} (från {1})", value, path) if value else ""
            return text

        refresh_user = add_placeholder(user_entry, values["user"], placeholder("user"))
        refresh_identity = add_placeholder(entries["identity"], values["identity"], placeholder("identity"))
        for variable in (folder, values["jump"]):
            variable.trace_add("write", lambda *_: (refresh_user(), refresh_identity()))

        error = ttk.Label(form, style="FieldError.TLabel", wraplength=px(420), justify="left")
        error.grid(row=row, column=0, columnspan=3, sticky="w", pady=(px(10), 0))
        row += 1
        test_status = tk.StringVar(dialog)
        test_result = ttk.Label(form, textvariable=test_status, style="Hint.TLabel", wraplength=px(420), justify="left")
        test_result.grid(row=row, column=0, columnspan=3, sticky="w")
        test_result.grid_remove()
        row += 1
        footer = ttk.Frame(form)
        footer.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(px(14), 0))
        test_button = ttk.Button(footer, text=tr("Testa anslutning"))
        test_button.pack(side="left")
        save_button = ttk.Button(footer, text=tr("Spara"), style="Primary.TButton")
        save_button.pack(side="right")
        ttk.Button(footer, text=tr("Avbryt"), command=dialog.destroy).pack(side="right", padx=(0, px(6)))
        testing = False

        def problems():
            """Field -> message for values that cannot be saved; the key "" is for the profile as a whole."""
            found = {}
            text = {name: variable.get().strip() for name, variable in values.items()}
            if creating:
                if not text["id"]:
                    found["id"] = tr("Ange ett profilnamn.")
                elif text["id"] in self.hosts:
                    found["id"] = tr("Profilnamnet finns redan.")
            if not text["address"]:
                found["address"] = tr("Ange värdadressen.")
            if not text["port"].isdigit() or not 1 <= int(text["port"]) <= 65535:
                found["port"] = tr("Porten ska vara ett tal mellan 1 och 65535.")
            if not found:
                try:
                    profile = Host(**{**text, "port": int(text["port"])})
                    route(self.hosts | {profile.id: profile}, profile.id)
                except ValueError as reason:
                    found[""] = str(reason)
            return found

        def validate():
            found = problems()
            shown = {name: message for name, message in found.items() if name in touched or name == "" or
                     validate.attempted}
            for name, entry in entries.items():
                if isinstance(entry, MenuCombobox):
                    continue
                wanted = "Invalid.TEntry" if name in shown else "TEntry"
                if str(entry.cget("style")) != wanted:
                    entry.configure(style=wanted)
            error.configure(text=next(iter(shown.values()), ""))
            save_button.state(["disabled"] if found else ["!disabled"])
            test_button.state(["disabled"] if found or testing else ["!disabled"])
            return found

        validate.attempted = False

        def form_profile():
            fields = {name: variable.get().strip() for name, variable in values.items()}
            fields["port"] = int(fields["port"])
            profile = Host(**fields)
            if folder.get() != host_folder(profile):
                profile = replace(profile, folder=folder.get())
            return profile

        def form_password(login):
            password = password_entry.get() if password_entry is not None else ""
            if password or not copy_password.get():
                return password
            if (login.address.casefold(), login.port, login.user) != (
                original_login.address.casefold(), original_login.port, original_login.user
            ):
                raise ValueError(tr("Ange lösenordet för den nya adressen eller användaren."))
            password = self.credentials.read(original_login)
            if password is None:
                raise ValueError(tr("Originalets sparade lösenord saknas."))
            return password

        def finish_test(message):
            nonlocal testing
            testing = False
            test_status.set(message)
            validate()

        def test_connection():
            nonlocal testing
            validate.attempted = True
            if testing or validate():
                return
            test_result.grid()
            try:
                profile = form_profile()
                hosts = self.hosts | {profile.id: profile}
                rows = server_rows(hosts, self.folders)
                chain = [effective_host(hop, rows, self.folder_auth) for hop in route(hosts, profile.id)]
                password = form_password(chain[-1])
            except (OSError, ValueError) as reason:
                finish_test(str(reason))
                return
            testing = True
            validate()
            test_status.set(tr("Startar anslutningstestet …"))
            self.test_profile_connection(dialog, chain, password or None, test_status.set, finish_test)

        def save():
            validate.attempted = True
            if validate():
                return
            try:
                profile = form_profile()
                if creating and profile.id in self.hosts:
                    raise ValueError(tr("Profilnamnet finns redan."))
                hosts = self.hosts | {profile.id: profile}
                route(hosts, profile.id)
                if (password_entry is not None and password_entry.get()) or copy_password.get():
                    rows = server_rows(hosts, self.folders)
                    login = effective_host(profile, rows, self.folder_auth)
                    password = form_password(login)
                    previous = self.credentials.record(login)
                    self.credentials.save(login, password)
                    try:
                        self.update_settings(hosts, self.books)
                    except (OSError, ValueError):
                        if previous is None:
                            self.credentials.remove(login)
                        else:
                            previous_user, previous_password = previous
                            self.credentials.save(login, previous_password, user=previous_user)
                        raise
                else:
                    self.update_settings(hosts, self.books)
                self.apply_item_icon(("server", profile.id), icon_field.value)
                self.refresh_hosts()
                self.host_list.selection_set(profile.id)
                self.host_list.see(profile.id)
                if password_entry is not None:
                    password_entry.delete(0, "end")
                dialog.destroy()
            except (OSError, ValueError) as reason:
                dialogs.showerror(tr("Kunde inte spara profilen"), str(reason), parent=dialog)

        save_button.configure(command=save)
        test_button.configure(command=test_connection)
        validate()
        for entry in (*entries.values(), *([password_entry] if password_entry is not None else [])):
            if not isinstance(entry, MenuCombobox):
                entry.bind("<Return>", lambda _event: save())
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        center_window(dialog, self.root)
        dialog.grab_set()
        (entries.get("id") or entries["address"]).focus_set()
