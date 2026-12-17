"""SFTP file operations and Windows Explorer integration."""
import ctypes
import os
import posixpath
import stat
import re
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

import dialogs
import window_state
from context_menu import ContextMenu
from i18n import tr
from theme import MONO, TEXT, WELL, center_window, native_window, px


def explorer_drop(window, receive):
    if sys.platform != "win32":
        return
    from ctypes import c_void_p, c_uint, c_size_t, c_ssize_t, WINFUNCTYPE
    api, shell = ctypes.windll.comctl32, ctypes.windll.shell32
    user = ctypes.windll.user32
    user.GetAncestor.restype = c_void_p
    hwnd = c_void_p(user.GetAncestor(c_void_p(window.winfo_id()), 2))
    signature = WINFUNCTYPE(c_ssize_t, c_void_p, c_uint, c_size_t, c_ssize_t, c_size_t, c_size_t)
    forward = api.DefSubclassProc
    forward.argtypes = signature._argtypes_[:4]
    forward.restype = c_ssize_t

    @signature
    def callback(handle, message, wparam, lparam, identifier, data):
        if message != 0x233:  # WM_DROPFILES
            return forward(handle, message, wparam, lparam)
        drop = c_void_p(wparam)
        try:
            query = shell.DragQueryFileW
            paths = []
            for index in range(query(drop, -1, None, 0)):
                size = query(drop, index, None, 0) + 1
                buffer = ctypes.create_unicode_buffer(size)
                if query(drop, index, buffer, size):
                    paths.append(Path(buffer.value))
            window.after_idle(receive, paths)
        finally:
            shell.DragFinish(drop)
        return 0

    if api.SetWindowSubclass(hwnd, callback, c_size_t(1), c_size_t(0)):
        shell.DragAcceptFiles(hwnd, True)

        def release(event):
            if event.widget is window:
                shell.DragAcceptFiles(hwnd, False)
                api.RemoveWindowSubclass(hwnd, callback, c_size_t(1))
        window.bind("<Destroy>", release, add="+")


def regular(client, path):
    attrs = client.lstat(path)
    if not stat.S_ISREG(attrs.st_mode or 0):
        raise ValueError(tr("Välj en vanlig fil."))
    return attrs


def read_preview(client, path):
    regular(client, path)
    limit = 256 * 1024
    with client.open(path, "rb") as stream:
        data = stream.read(limit + 1)
    if b"\0" in data:
        raise ValueError(tr("Binära filer kan inte förhandsgranskas."))
    return data[:limit].decode("utf-8-sig", "replace") + (
        tr("\n… Visar endast de första 256 KiB.") if len(data) > limit else "")


def delete_remote(client, path, size, modified):
    attrs = regular(client, path)
    if (attrs.st_size, attrs.st_mtime) != (size, modified):
        raise ValueError(tr("Filen har ändrats. Uppdatera mappen och försök igen."))
    client.remove(path)


def safe_batch_target(folder, name):
    # Remote filenames must be plain Windows filenames, including on other test platforms.
    if not name or name.rstrip(" .") != name:
        return None
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", name.split(".")[0].rstrip(), re.I):
        return None
    if any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name):
        return None
    return folder / name


def modified_at(entry):
    try:
        return datetime.fromtimestamp(entry.st_mtime).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, TypeError, ValueError):
        return ""


class FileTools:
    def setup_files(self, toolbar, bookmarks):
        self.bookmarks = bookmarks
        self.hidden = tk.BooleanVar(self)
        self.sort_column, self.descending = "#0", False
        self.listing = []
        self.pending = []
        self.failures = []
        self.batch_count = 0
        self.tree.column("modified", width=px(148), stretch=False)
        self.tree.bind("<Button-3>", self.file_menu)
        self.tree.bind("<Delete>", lambda _: self.delete_selected())
        self.crumbs = ttk.Frame(toolbar)
        self.crumbs.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(px(6), 0))
        ttk.Checkbutton(toolbar, text=tr("Visa dolda"), variable=self.hidden, command=self.render_files).grid(
            row=1, column=3, pady=(px(6), 0))
        self.star = ttk.Button(toolbar, text=tr("Bokmärken"), command=self.bookmark_menu)
        self.star.grid(row=0, column=4, padx=(px(6), 0))
        self.queue_label = ttk.Label(self.transfer_panel, style="Hint.TLabel", width=1)
        self.queue_label.grid(row=4, column=0, columnspan=3, sticky="ew")
        def mapped(event):
            if event.widget is self:
                self.unbind("<Map>", binding)
                explorer_drop(self, self.drop_files)
        binding = self.bind("<Map>", mapped, add="+")

    def drop_files(self, paths):
        if not self.connected or self.busy or not paths or not all(p.is_file() for p in paths):
            self.bell()
            self.status.set(tr("Släpp vanliga filer när mappen är redo."))
            return
        folder = self.folder
        if dialogs.askyesno(tr("Ladda upp…"), tr("Ladda upp {0} filer till {1} på {2}?",
                            len(paths), folder, self.route_ids[-1]), parent=self):
            self.enqueue([("upload", path, folder) for path in paths])

    def bookmark_menu(self):
        if self.busy or not self.connected or not self.bookmarks:
            return
        key = self.route_ids[-1]
        data = window_state.load(self.bookmarks)
        paths = data.get(key, [])
        if not isinstance(paths, list):
            paths = []
        paths = [p for p in paths if isinstance(p, str) and p.startswith("/")]
        folder = self.folder

        def toggle():
            data[key] = [p for p in paths if p != folder] if folder in paths else paths + [folder]
            if not window_state.save(self.bookmarks, data):
                raise OSError(tr("Kunde inte spara bokmärken."))
        menu = ContextMenu(self)
        menu.add_command(label=tr("Ta bort bokmärke") if folder in paths else tr("Bokmärk mappen"), command=toggle)
        if paths:
            menu.add_separator()
        for path in sorted(paths):
            menu.add_command(label=path, command=lambda p=path: self.browse(p))
        menu.show(self.star.winfo_rootx(), self.star.winfo_rooty() + self.star.winfo_height())

    def breadcrumbs(self):
        for widget in self.crumbs.winfo_children():
            widget.destroy()
        path = "/"
        parts = [("/", "/")]
        for name in self.folder.strip("/").split("/"):
            if name:
                path = posixpath.join(path, name)
                parts.append((name, path))
        for index, (name, path) in enumerate(parts):
            if index:
                ttk.Label(self.crumbs, text="›").pack(side="left")
            if 0 < index < len(parts) - 3:
                if index == 1:
                    ttk.Label(self.crumbs, text="…").pack(side="left")
                continue
            ttk.Button(self.crumbs, text=name[:15], style="Compact.TButton", width=min(15, len(name)),
                       command=lambda p=path: self.browse(p)).pack(side="left")

    def sort_by(self, column):
        self.descending = self.sort_column == column and not self.descending
        self.sort_column = column
        self.render_files()

    def render_files(self):
        for column, title in zip(("#0", "type", "size", "modified"),
                                 (tr("Namn"), tr("Typ"), tr("Storlek"), tr("Ändrad"))):
            arrow = (" ↓" if self.descending else " ↑") if column == self.sort_column else ""
            self.tree.heading(column, text=title + arrow, command=lambda c=column: self.sort_by(c))
        rows = [e for e in self.listing if self.hidden.get() or not e.filename.startswith(".")]
        key = {"#0": lambda e: e.filename.casefold(), "type": lambda e: stat.S_IFMT(e.st_mode or 0),
               "size": lambda e: e.st_size or 0, "modified": lambda e: e.st_mtime or 0}[self.sort_column]
        rows.sort(key=key, reverse=self.descending)
        rows.sort(key=lambda e: not stat.S_ISDIR(e.st_mode or 0))
        selected = {self.entries[i].filename for i in self.tree.selection()}
        self.populate(rows, selected)

    def file_menu(self, event):
        row = self.tree.identify_row(event.y)
        if not row or self.busy or not self.connected:
            return
        if row not in self.tree.selection():
            self.tree.selection_set(row)
        entries = self.selected_files()
        menu = ContextMenu(self)

        def copy():
            self.clipboard_clear()
            self.clipboard_append("\n".join(posixpath.join(self.folder, e.filename) for e in entries))
        menu.add_command(label=tr("Kopiera fullständig sökväg"), command=copy, icon="copy")
        if all(not stat.S_ISDIR(e.st_mode or 0) for e in entries):
            menu.add_command(label=tr("Ladda ned…"), command=self.download)
            menu.add_command(label=tr("Ladda ned som ZIP…"), command=self.save_zip)
        if len(entries) == 1 and stat.S_ISREG(entries[0].st_mode or 0):
            path = posixpath.join(self.folder, entries[0].filename)
            menu.add_command(label=tr("Förhandsgranska"), command=lambda: self.submit("preview", path))
            menu.add_separator()
            menu.add_command(label=tr("Ta bort fil…"), command=self.delete_selected, icon="remove", shortcut="Delete")
        menu.show(event.x_root, event.y_root)

    def selected_files(self):
        return [self.entries[row] for row in self.tree.selection()]

    def delete_selected(self):
        entries = self.selected_files()
        if self.busy or not self.connected or len(entries) != 1 or not stat.S_ISREG(entries[0].st_mode or 0):
            return
        entry = entries[0]
        path = posixpath.join(self.folder, entry.filename)
        if dialogs.askyesno(tr("Ta bort fil…"), tr("Ta bort filen permanent från {0}?\n\n{1}\n\nDet går inte att ångra.",
                            self.route_ids[-1], repr(path)), parent=self, destructive=True):
            self.submit("delete", path, entry.st_size, entry.st_mtime)

    def preview(self, path, content):
        window = tk.Toplevel(self)
        window.title(path)
        native_window(window)
        center_window(window, self, (px(720), px(480)))
        box = tk.Text(window, font=MONO, background=WELL, foreground=TEXT, wrap="word", padx=px(12), pady=px(10))
        scroll = ttk.Scrollbar(window, command=box.yview)
        scroll.pack(side="right", fill="y")
        box.configure(yscrollcommand=scroll.set)
        box.pack(fill="both", expand=True)
        box.insert("1.0", content)
        box.configure(state="disabled")
        window.bind("<Escape>", lambda _: window.destroy())

    def enqueue(self, jobs):
        if self.busy or not jobs or not self.connected:
            return
        self.pending = jobs
        sizes = {e.filename: e.st_size for e in self.listing}
        self.sizes = []
        for operation, source, _ in jobs:
            try:
                size = source.stat().st_size if operation == "upload" else sizes.get(posixpath.basename(source))
            except OSError:
                size = None
            self.sizes.append(size)
        self.batch_count = len(jobs)
        self.failures.clear()
        self.next_job()

    def next_job(self):
        operation, source, target = self.pending.pop(0)
        self.sizes.pop(0)
        if operation == "download":
            self.submit(operation, source, target, False)
        else:
            self.submit(operation, source, target)
        self.transfer_name.set(f"{self.batch_count - len(self.pending)} / {self.batch_count}   ·   "
                               + self.transfer_name.get())
        waiting = "  ·  ".join(posixpath.basename(str(p)) if op == "download" else p.name
                               for op, p, _ in self.pending[:5])
        self.queue_label.configure(text=tr("I kö ({0})   {1}", len(self.pending), waiting) if waiting else "")

    def batch_download(self, entries):
        selected = filedialog.askdirectory(parent=self, title=tr("Ladda ned…"))
        if not selected:
            return
        jobs, names = [], set()
        for entry in entries:
            target = safe_batch_target(Path(selected), entry.filename)
            if target is None or target in names or os.path.lexists(target):
                dialogs.showwarning(tr("Ladda ned…"), tr("Namnet är ogiltigt eller upptaget: {0}", entry.filename),
                                    parent=self)
                return
            names.add(target)
            jobs.append(("download", posixpath.join(self.folder, entry.filename), target))
        self.enqueue(jobs)
