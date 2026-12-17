from __future__ import annotations

import errno
import os
import posixpath
import queue
import socket
import stat
import tempfile
import threading
import tkinter as tk
import zipfile
from collections import deque
from contextlib import contextmanager
from math import ceil
from pathlib import Path
from time import localtime, monotonic
from tkinter import filedialog, ttk
from uuid import uuid4

import paramiko

from i18n import tr
import dialogs
from icons import icon_set
from file_tools import FileTools, safe_batch_target, delete_remote, modified_at, read_preview
from ssh_session import ConnectionCancelled
from theme import ACCENT, MUTED, ON_ACCENT, center_window, native_window, px
from ui_actions import Tooltip, ask_ssh_prompt


def directory_contents(client, path):
    folder = client.normalize(path)
    entries = [entry for entry in client.listdir_attr(folder)
               if entry.filename not in {"", ".", ".."} and "/" not in entry.filename and "\x00" not in entry.filename]
    return folder, sorted(entries, key=lambda entry: (
        not stat.S_ISDIR(entry.st_mode or 0), entry.filename.casefold(),
    ))


class TransferCancelled(Exception):
    pass


class TransferProgress:
    def __init__(self):
        self.condition = threading.Condition()
        self.bytes_done = 0
        self.total = None
        self.phase = "running"
        self.connection_open = None
        self.samples = deque()

    def snapshot(self):
        with self.condition:
            speed = remaining = None
            if self.phase == "running" and self.samples:
                now = monotonic()
                if now - self.samples[-1][0] >= 0.25:
                    self.samples.append((now, self.bytes_done))
                # Average the most recent five seconds, retaining the preceding sample for the baseline.
                while len(self.samples) > 1 and self.samples[1][0] <= now - 5:
                    self.samples.popleft()
                start, initial_bytes = self.samples[0]
                elapsed = now - start
                moved = self.bytes_done - initial_bytes
                if elapsed >= 0.5 and moved > 0:
                    speed = moved / elapsed
                    if self.total is not None:
                        remaining = (self.total - self.bytes_done) / speed
            return self.bytes_done, self.total, self.phase, speed, remaining

    def toggle_pause(self):
        with self.condition:
            if self.phase == "running":
                self.phase = "pausing"
            elif self.phase in {"pausing", "paused"}:
                self.samples.clear()
                self.phase = "running"
                self.condition.notify_all()

    def cancel(self):
        with self.condition:
            if self.phase != "finishing":
                self.phase = "cancelling"
                self.condition.notify_all()

    def checkpoint(self, bytes_done, total, *, finishing=False):
        with self.condition:
            self.bytes_done = bytes_done
            self.total = max(total, bytes_done) if total is not None else None
            if self.phase == "pausing":
                self.phase = "paused"
            while self.phase == "paused":
                if self.connection_open is not None and not self.connection_open():
                    raise EOFError(tr("Anslutningen bröts under pausen."))
                self.condition.wait(0.25)
            if self.phase == "cancelling":
                raise TransferCancelled()
            if finishing:
                self.phase = "finishing"
            elif not self.samples:
                self.samples.append((monotonic(), self.bytes_done))


def format_bytes(size):
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if size < 1000 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}".replace(".", ",")
        size /= 1000


def format_remaining(seconds):
    hours, seconds = divmod(ceil(seconds), 3600)
    minutes, seconds = divmod(seconds, 60)
    if hours:
        return tr("{0} tim {1} min", hours, minutes)
    if minutes:
        return f"{minutes} min {seconds} s"
    return f"{seconds} s"


def stream_file(client, source, file, transfer, total, offset, overall):
    with client.open(source, "rb") as remote:
        size = 0
        while total is not None and size < total:
            block_size = min(1024 * 1024, total - size)
            # Consume all prefetched replies before allowing a pause or cancellation.
            remote.prefetch(file_size=size + block_size, max_concurrent_requests=32)
            block = remote.read(block_size)
            if len(block) != block_size:
                raise OSError(tr("Serverfilen blev kortare under nedladdningen."))
            file.write(block)
            size += len(block)
            transfer.checkpoint(offset + size, overall)
        # Read to EOF if the server did not report a size or the file grew during the transfer.
        while block := remote.read(32768):
            file.write(block)
            size += len(block)
            transfer.checkpoint(offset + size, None)
    return size


@contextmanager
def staged_download(destination, overwrite):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".ssh-workflow-", delete=False) as file:
            temporary = Path(file.name)
            yield file
        if overwrite:
            os.replace(temporary, destination)
        elif os.name == "nt":
            os.rename(temporary, destination)  # On Windows rename never replaces an existing path.
        else:
            os.link(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def download_file(client, source, destination, transfer, *, overwrite=True):
    attrs = client.stat(source)
    if not stat.S_ISREG(attrs.st_mode or 0):
        raise ValueError(tr("Välj en vanlig fil att ladda ned."))
    total = attrs.st_size
    transfer.checkpoint(0, total)
    with staged_download(destination, overwrite) as file:
        size = stream_file(client, source, file, transfer, total, 0, total)
        transfer.checkpoint(size, size, finishing=True)


def download_zip(client, sources, destination, transfer):
    """Stream regular files into a local archive, publishing only a complete ZIP."""
    members = []
    names = set()
    for path in sources:
        transfer.checkpoint(0, None)
        name = posixpath.basename(path)
        if safe_batch_target(Path("."), name) is None or name.casefold() in names:
            raise ValueError(tr("Namnet är ogiltigt eller upptaget: {0}", name))
        names.add(name.casefold())
        attrs = client.stat(path)
        if not stat.S_ISREG(attrs.st_mode or 0):
            raise ValueError(tr("Välj en vanlig fil att ladda ned."))
        try:
            stamp = localtime(attrs.st_mtime)[:6]
        except (OSError, ValueError, OverflowError):
            stamp = localtime()[:6]
        info = zipfile.ZipInfo(name, stamp if 1980 <= stamp[0] <= 2107 else localtime()[:6])
        info.compress_type = zipfile.ZIP_DEFLATED
        members.append((path, info, attrs.st_size))
    total = sum(size for _, _, size in members) if all(m[2] is not None for m in members) else None
    done = 0
    transfer.checkpoint(done, total)
    with staged_download(destination, True) as file:
        with zipfile.ZipFile(file, "w") as archive:
            for path, info, size in members:
                transfer.checkpoint(done, total)
                with archive.open(info, "w", force_zip64=True) as output:
                    actual = stream_file(client, path, output, transfer, size, done, total)
                done += actual
                if actual != size:
                    total = None
        transfer.checkpoint(done, done, finishing=True)


def upload_file(client, source, folder, transfer):
    transfer.checkpoint(0, source.stat().st_size)
    destination = posixpath.join(folder, source.name)
    try:
        client.lstat(destination)
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError(errno.EEXIST, tr("En fil med samma namn finns redan på servern"), source.name)
    temporary = posixpath.join(folder, f".ssh-workflow-{uuid4().hex}.part")
    try:
        attrs = client.put(str(source), temporary, callback=transfer.checkpoint)
        transfer.checkpoint(attrs.st_size, attrs.st_size, finishing=True)
        # Standard SFTP rename fails if the destination appeared during the transfer.
        client.rename(temporary, destination)
    except (OSError, EOFError, paramiko.SSHException, TransferCancelled):
        try:
            client.remove(temporary)
        except (OSError, EOFError, paramiko.SSHException):
            pass
        raise


class SFTPView(FileTools, tk.Toplevel):
    def __init__(self, owner, ssh, chain, prompt_lock, on_close, bookmarks=None):
        super().__init__(owner)
        self.chain = chain
        self.route_ids = tuple(host.id for host in chain)
        self.ssh = ssh
        self.prompt_lock = prompt_lock
        self.on_close = on_close
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.commands = queue.Queue()
        self.poll_job = None
        self.folder = None
        self.entries = {}
        self.connected = False
        self.busy = False
        self.transfer = None
        self.transfer_summary = ""
        self.title(tr("Filöverföring · {0}", chain[-1].id))
        native_window(self)
        self.minsize(px(630), px(350))
        self.protocol("WM_DELETE_WINDOW", self.close)

        page = ttk.Frame(self, padding=px(12))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, px(8)))
        toolbar.columnconfigure(2, weight=1)
        self.up = ttk.Button(toolbar, text=tr("Upp"), command=lambda: self.browse(".."))
        self.up.grid(row=0, column=0, padx=(0, px(8)))
        ttk.Label(toolbar, text=tr("Servermapp")).grid(row=0, column=1, padx=(0, px(6)))
        self.path = tk.StringVar(self)
        self.address = ttk.Entry(toolbar, textvariable=self.path)
        self.address.grid(row=0, column=2, sticky="ew")
        self.address.bind("<Return>", lambda _event: self.browse(self.path.get()))
        self.refresh = ttk.Button(toolbar, text=tr("Uppdatera"), command=self.refresh_folder)
        self.refresh.grid(row=0, column=3, padx=(px(8), 0))

        self.tree = ttk.Treeview(page, columns=("type", "size", "modified"), selectmode="extended")
        self.tree.heading("#0", text=tr("Namn"))
        self.tree.heading("type", text=tr("Typ"))
        self.tree.heading("size", text=tr("Storlek"))
        self.tree.column("type", width=px(72), stretch=False)
        self.tree.column("size", width=px(108), stretch=False, anchor="e")
        self.tree.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(page, orient="vertical", command=self.tree.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        icons = icon_set(self._root())
        self.boxes = (icons.get("box", MUTED, size=px(18), pad=(0, px(6))),
                      icons.get("box_checked", ACCENT, second=ON_ACCENT, size=px(18), pad=(0, px(6))))
        self.checked = set()
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.update_controls())
        self.tree.bind("<Button-1>", self.click_box)
        self.tree.bind("<Control-a>", self.select_files)
        self.tree.bind("<Control-A>", self.select_files)
        self.tree.bind("<Escape>", self.clear_files)
        self.tree.bind("<Double-Button-1>", self.open_row)
        self.tree.bind("<Return>", lambda _event: self.open_entry(self.selected_entry()))

        self.transfer_panel = ttk.Frame(page)
        self.transfer_panel.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(8), 0))
        self.transfer_panel.columnconfigure(0, weight=1)
        self.transfer_name = tk.StringVar(self)
        self.transfer_detail = tk.StringVar(self)
        self.transfer_timing = tk.StringVar(self)
        self.transfer_bytes = ""
        ttk.Label(self.transfer_panel, textvariable=self.transfer_name, wraplength=px(570)).grid(
            row=0, column=0, columnspan=3, sticky="w",
        )
        self.progress = ttk.Progressbar(
            self.transfer_panel, maximum=100, mode="determinate", style="FileTransfer.Horizontal.TProgressbar",
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=px(4))
        transfer_amount = ttk.Label(self.transfer_panel, textvariable=self.transfer_detail)
        transfer_amount.grid(row=2, column=0, sticky="w")
        Tooltip(transfer_amount, lambda: self.transfer_bytes)
        ttk.Label(self.transfer_panel, textvariable=self.transfer_timing).grid(row=3, column=0, sticky="w")
        self.pause_button = ttk.Button(self.transfer_panel, text=tr("Pausa"), command=self.toggle_transfer_pause)
        self.pause_button.grid(row=1, column=1, rowspan=2, padx=px(8))
        self.cancel_button = ttk.Button(self.transfer_panel, text=tr("Avbryt"), command=self.cancel_transfer)
        self.cancel_button.grid(row=1, column=2, rowspan=2)
        self.transfer_panel.grid_remove()

        footer = ttk.Frame(page)
        footer.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(px(8), 0))
        footer.columnconfigure(0, weight=1)
        self.status = tk.StringVar(self)
        ttk.Label(footer, textvariable=self.status, wraplength=px(300)).grid(row=1, column=0, sticky="w")
        selection = ttk.Frame(footer)
        selection.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, px(8)))
        self.select_button = ttk.Button(selection, text=tr("Markera alla filer"), style="Cell.TButton",
                                        command=self.select_files)
        self.select_button.pack(side="left")
        Tooltip(self.select_button, "Ctrl+A")
        self.clear_button = ttk.Button(selection, text=tr("Avmarkera"), style="CardGhost.TButton",
                                       command=self.clear_files)
        self.clear_button.pack(side="left", padx=px(8))
        self.selection_info = ttk.Label(selection, style="Hint.TLabel")
        self.selection_info.pack(side="right")
        self.download_button = ttk.Button(footer, text=tr("Ladda ned…"), command=self.download, style="Primary.TButton")
        self.download_button.grid(row=1, column=1, padx=px(8))
        self.zip_button = ttk.Button(footer, text=tr("Ladda ned som ZIP…"), command=self.save_zip)
        self.zip_button.grid(row=1, column=2, padx=(0, px(8)))
        self.upload_button = ttk.Button(footer, text=tr("Ladda upp…"), command=self.upload)
        self.upload_button.grid(row=1, column=3)
        self.setup_files(toolbar, bookmarks)
        center_window(self, owner, size=(px(850), px(550)))
        self.start()
        self.poll_job = self.after(60, self.poll)

    def start(self):
        self.commands = queue.Queue()
        self.busy = True
        self.status.set(tr("Ansluter …"))
        self.update_controls()
        threading.Thread(target=self.worker, daemon=True).start()

    def prompt(self, *details):
        answer = []
        done = threading.Event()
        self.events.put(("prompt", (details, answer, done)))
        while not done.wait(0.1):
            if self.stop.is_set():
                raise ConnectionCancelled()
        if self.stop.is_set():
            raise ConnectionCancelled()
        return answer[0]

    def worker(self):
        try:
            with self.ssh.connect(self.chain, self.prompt) as client:
                if self.stop.is_set():
                    return
                transport = client.get_transport()
                with transport.open_session(timeout=12) as channel:
                    channel.settimeout(20)
                    timer = threading.Timer(15, channel.close)
                    timer.daemon = True
                    timer.start()
                    try:
                        channel.invoke_subsystem("sftp")
                        sftp = paramiko.SFTPClient(channel)
                    finally:
                        timer.cancel()
                    with sftp:
                        self.events.put(("page", (*directory_contents(sftp, "."), tr("Ansluten med SFTP."))))
                        self.transfer_loop(sftp, channel, transport)
        except ConnectionCancelled:
            self.events.put(("closed", tr("Anslutningen avbröts.")))
        except (OSError, EOFError, paramiko.SSHException, ValueError) as error:
            self.events.put(("closed", tr("SFTP-anslutningen stängdes. {0}", error)))
        else:
            self.events.put(("closed", tr("SFTP-anslutningen stängdes.")))

    def transfer_loop(self, client, channel, transport):
        while not self.stop.is_set() and not channel.closed and transport.is_active():
            try:
                operation, args, transfer = self.commands.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if transfer is not None:
                    transfer.connection_open = lambda: not channel.closed and transport.is_active()
                if operation == "browse":
                    self.events.put(("page", (*directory_contents(client, *args), "")))
                elif operation == "download":
                    source, destination, *options = args
                    download_file(client, source, destination, transfer, overwrite=options[0] if options else True)
                    self.events.put(("done", tr("Nedladdad. {0}", destination.name)))
                elif operation == "zip":
                    download_zip(client, *args, transfer)
                    self.events.put(("done", tr("Nedladdad. {0}", args[1].name)))
                elif operation == "preview":
                    self.events.put(("preview", (args[0], read_preview(client, *args))))
                elif operation == "delete":
                    delete_remote(client, *args)
                    folder = posixpath.dirname(args[0])
                    self.events.put(("page", (*directory_contents(client, folder), tr("Filen togs bort."))))
                elif operation == "upload":
                    source, folder = args
                    upload_file(client, source, folder, transfer)
                    self.events.put(("page", (*directory_contents(client, folder), tr("Uppladdad. {0}", source.name))))
            except TransferCancelled:
                self.events.put(("done", tr("Filöverföringen avbröts.")))
            except socket.timeout:
                raise
            except (OSError, ValueError) as error:
                self.events.put(("error", str(error)))

    @property
    def transferring(self):
        return self.transfer is not None

    def toggle_transfer_pause(self):
        if self.transfer is not None:
            self.transfer.toggle_pause()
            self.update_transfer_progress()

    def cancel_transfer(self):
        if self.transfer is not None:
            self.pending.clear()
            self.batch_count = 0
            self.queue_label.configure(text="")
            self.transfer.cancel()
            self.update_transfer_progress()

    def update_transfer_progress(self):
        if self.transfer is None:
            self.transfer_summary = ""
            return
        done, total, phase, speed, remaining = self.transfer.snapshot()
        percent = done * 100 // total if total else 100 if total == 0 else 0
        self.progress.configure(value=percent)
        if total is None:
            detail = tr("{0} överfört", format_bytes(done)) if done else tr("Förbereder …")
            exact = tr("{0} byte överfört", f"{done:,}") if done else ""
        else:
            detail = tr("{0} av {1}  ·  {2} %", format_bytes(done), format_bytes(total), percent)
            exact = tr("{0} av {1} byte", f"{done:,}", f"{total:,}")
        self.transfer_detail.set(detail)
        self.transfer_bytes = exact.replace(",", " ")
        state = {
            "pausing": tr("Pausar …"), "paused": tr("Pausad"), "cancelling": tr("Avbryter …"), "finishing": tr("Slutför …"),
        }.get(phase)
        brief = state or (f"{format_bytes(speed)}/s" if speed is not None else tr("Mäter …"))
        amount = f"{percent} %" if total is not None else format_bytes(done)
        self.transfer_summary = f"{amount} · {brief}"
        if state is not None:
            timing = state
        elif speed is not None:
            timing = f"{format_bytes(speed)}/s"
            if remaining is not None:
                if self.pending and None not in self.sizes:
                    remaining += sum(self.sizes) / speed
                timing += tr("  ·  Cirka {0} kvar", format_remaining(remaining))
        elif total == done:
            timing = ""
        else:
            timing = tr("Beräknar hastighet och tid kvar …")
        self.transfer_timing.set(timing)
        active = phase not in {"cancelling", "finishing"}
        self.pause_button.configure(text=tr("Fortsätt") if phase in {"pausing", "paused"} else tr("Pausa"),
                                    state="normal" if active else "disabled")
        self.cancel_button.configure(state="normal" if active else "disabled")

    def poll(self):
        self.poll_job = None
        for _ in range(32):
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "prompt":
                if not self.prompt_lock.acquire(blocking=False):
                    self.events.put((event, payload))
                    break
                details, answer, done = payload
                value = None
                try:
                    value = ask_ssh_prompt(self, tr("Filöverföring"), *details)
                finally:
                    self.prompt_lock.release()
                    answer.append(value)
                    done.set()
                if self.stop.is_set():
                    return
            else:
                self.busy = False
                self.transfer = None
                self.transfer_panel.grid_remove()
                if event == "preview":
                    self.preview(*payload)
                    self.status.set("")
                elif event == "page":
                    self.connected = True
                    self.show_folder(*payload)
                else:
                    if event == "closed":
                        self.connected = False
                        self.pending.clear()
                        self.batch_count = 0
                    self.status.set(payload)
                if self.batch_count:
                    if event == "error":
                        self.failures.append(self.transfer_name.get() + " · " + payload)
                    if self.pending:
                        self.next_job()
                    else:
                        count, self.batch_count = self.batch_count, 0
                        self.queue_label.configure(text="")
                        if count > 1:
                            self.status.set(tr("{0} av {1} filer överförda", count - len(self.failures), count))
                            if self.failures:
                                dialogs.showwarning(tr("Filöverföring"), "\n".join(self.failures), parent=self)
                self.update_controls()
        self.update_transfer_progress()
        self.poll_job = self.after(60, self.poll)

    def show_folder(self, folder, entries, message):
        self.folder = folder
        self.path.set(folder)
        self.listing = entries
        self.breadcrumbs()
        self.tree.selection_set(())
        self.render_files()
        if message:
            self.status.set(message)

    def populate(self, entries, selected):
        self.tree.delete(*self.tree.get_children())
        self.entries.clear()
        self.checked.clear()
        for entry in entries:
            mode = entry.st_mode or 0
            directory = stat.S_ISDIR(mode)
            kind = tr("Mapp") if directory else tr("Länk") if stat.S_ISLNK(mode) else tr("Fil")
            size = format_bytes(entry.st_size) if entry.st_size is not None and not directory else ""
            row = self.tree.insert("", "end", text=entry.filename, values=(kind, size, modified_at(entry)),
                                   image="" if directory else self.boxes[0])
            self.entries[row] = entry
            if entry.filename in selected:
                self.tree.selection_add(row)
        if not self.busy:
            self.status.set(tr("{0} objekt", len(entries)))
        self.update_controls()

    def select_files(self, _event=None):
        self.tree.selection_set([row for row, entry in self.entries.items() if not stat.S_ISDIR(entry.st_mode or 0)])
        self.tree.focus_set()
        return "break"

    def clear_files(self, _event=None):
        self.tree.selection_set(())
        return "break"

    def click_box(self, event):
        row = self.tree.identify_row(event.y)
        if row and self.tree.identify_element(event.x, event.y).endswith("image"):
            self.tree.focus_set()
            self.tree.focus(row)
            self.tree.selection_toggle(row)
            return "break"

    def save_zip(self):
        entries = self.selected_files()
        if self.busy or not self.connected or not entries or any(stat.S_ISDIR(e.st_mode or 0) for e in entries):
            return
        sources = [posixpath.join(self.folder, e.filename) for e in entries]
        path = filedialog.asksaveasfilename(parent=self, title=tr("Ladda ned som ZIP…"), initialfile="download.zip",
                                            defaultextension=".zip", filetypes=[("ZIP", "*.zip")])
        if path and not self.stop.is_set():
            self.submit("zip", sources, Path(path))

    def selected_entry(self):
        selected = self.tree.selection()
        return self.entries.get(selected[0]) if selected else None

    def update_controls(self):
        ready = self.connected and not self.busy
        for control in (self.address, self.upload_button):
            control.configure(state="normal" if ready else "disabled")
        self.up.configure(state="normal" if ready and self.folder != "/" else "disabled")
        self.refresh.configure(text=tr("Uppdatera") if self.connected else tr("Anslut igen"),
                               state="disabled" if self.busy else "normal")
        entries = self.selected_files()
        can_download = entries and all(not stat.S_ISDIR(e.st_mode or 0) for e in entries)
        selected = set(self.tree.selection())
        for row in self.checked ^ selected:
            if row in self.entries and not stat.S_ISDIR(self.entries[row].st_mode or 0):
                self.tree.item(row, image=self.boxes[row in selected])
        self.checked = selected
        self.select_button.configure(state="normal" if self.entries and self.connected else "disabled")
        self.clear_button.configure(state="normal" if entries else "disabled")
        if can_download:
            text = tr("1 fil markerad") if len(entries) == 1 else tr("{0} filer markerade", len(entries))
            if all(e.st_size is not None and stat.S_ISREG(e.st_mode or 0) for e in entries):
                text += "   ·   " + format_bytes(sum(e.st_size for e in entries))
        else:
            text = tr("Välj endast filer för nedladdning.") if entries else tr("Välj filer med kryssrutorna, Ctrl eller Skift.")
        self.selection_info.configure(text=text)
        for button in (self.download_button, self.zip_button):
            button.configure(state="normal" if ready and can_download else "disabled")

    def submit(self, operation, *args):
        if not self.connected or self.busy:
            return
        self.busy = True
        if operation in ("upload", "download", "zip"):
            self.transfer = TransferProgress()
            label = tr("Laddar upp {0}", args[0].name) if operation == "upload" else tr("Laddar ned {0}", args[1].name)
            if operation == "zip":
                label = tr("Skapar ZIP · {0}", args[1].name)
            self.transfer_name.set(label)
            self.transfer_panel.grid()
            self.update_transfer_progress()
        messages = {"browse": tr("Läser mapp …"), "preview": tr("Förhandsgranska"), "delete": tr("Ta bort fil…")}
        self.status.set(messages.get(operation, ""))
        self.update_controls()
        self.commands.put((operation, args, self.transfer))

    def refresh_folder(self):
        if self.connected:
            self.browse(self.folder)
        elif not self.busy:
            self.start()

    def browse(self, path):
        if self.folder is not None:
            self.submit("browse", posixpath.join(self.folder, path))

    def open_row(self, event):
        self.open_entry(self.entries.get(self.tree.identify_row(event.y)))

    def open_entry(self, entry):
        if entry is not None and (stat.S_ISDIR(entry.st_mode or 0) or stat.S_ISLNK(entry.st_mode or 0)):
            self.browse(entry.filename)

    def download(self):
        entry = self.selected_entry()
        if not self.connected or self.busy or entry is None:
            return
        entries = self.selected_files()
        if any(stat.S_ISDIR(e.st_mode or 0) for e in entries):
            return
        if len(entries) > 1:
            return self.batch_download(entries)
        initial = "".join("_" if char in '<>:"/\\|?*' or ord(char) < 32 else char for char in entry.filename)
        destination = filedialog.asksaveasfilename(parent=self, title=tr("Spara fil från servern"), initialfile=initial)
        if destination and not self.stop.is_set():
            self.submit("download", posixpath.join(self.folder, entry.filename), Path(destination))

    def upload(self):
        if not self.connected or self.busy:
            return
        sources = filedialog.askopenfilenames(parent=self, title=tr("Välj fil att ladda upp"))
        if sources and not self.stop.is_set():
            self.enqueue([("upload", Path(source), self.folder) for source in sources])

    def close(self):
        if not self.transferring or dialogs.askyesno(
            tr("Avbryt filöverföring"), tr("En filöverföring pågår. Vill du avbryta och stänga fönstret?"), parent=self,
        ):
            self.destroy()

    def destroy(self):
        self.stop.set()
        if self.transfer is not None:
            self.transfer.cancel()
        if self.poll_job is not None:
            self.after_cancel(self.poll_job)
            self.poll_job = None
        self.on_close(self)
        super().destroy()
