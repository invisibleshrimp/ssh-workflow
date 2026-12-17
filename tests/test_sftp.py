"""Use a real local SFTP protocol peer to exercise the shared login and file operations."""
import os
import posixpath
import secrets
import socket
import threading
import zipfile
import tkinter as tk
from contextlib import nullcontext
from time import monotonic, sleep
from types import SimpleNamespace
from tkinter import ttk
from unittest.mock import patch

import paramiko

from fixture import Results, make_sandbox, pump, start_app

from app import App
from sftp_view import TransferProgress, download_file, format_bytes, format_remaining, upload_file
from ssh_core import Host
from theme import SUCCESS, WELL
from ui_actions import context_menu


results = Results("sftp")
results.check("file sizes use decimal units and a Swedish decimal separator",
              [format_bytes(size) for size in (372, 1280, 1340000, 1300000000)]
              == ["372 B", "1,3 kB", "1,3 MB", "1,3 GB"])

clock = [100.0]
with patch("sftp_view.monotonic", side_effect=lambda: clock[0]):
    estimate = TransferProgress()
    estimate.checkpoint(0, 10240)
    results.check("an estimate waits for measured progress", estimate.snapshot()[3:] == (None, None))
    clock[0] += 2
    estimate.checkpoint(4096, 10240)
    results.check("speed and ETA use transferred bytes and elapsed time",
                  estimate.snapshot()[3:] == (2048.0, 3.0) and format_remaining(62.1) == "1 min 3 s")
    estimate.toggle_pause()
    clock[0] += 60
    results.check("a paused transfer hides its old speed and ETA", estimate.snapshot()[3:] == (None, None))
    estimate.toggle_pause()
    estimate.checkpoint(4096, 10240)
    clock[0] += 1
    estimate.checkpoint(6144, 10240)
    results.check("time spent paused does not reduce the resumed speed", estimate.snapshot()[3:] == (2048.0, 2.0))
    for _ in range(6):
        clock[0] += 1
        estimate.snapshot()
    results.check("an old estimate expires when the transfer stalls", estimate.snapshot()[3:] == (None, None))

settings = make_sandbox("sftp")
root, app = start_app(settings)
remote = settings.parent / "remote"
remote.mkdir()
(remote / "docs").mkdir()
(remote / "docs" / "report.txt").write_bytes(b"server report")
local = settings.parent / "upload.txt"
local.write_bytes(b"local report")
destination = settings.parent / "download.txt"
host = Host("sftp-demo", "sftp-demo.example", user="demo-user")
app.update_settings({host.id: host}, app.books)
app.refresh_hosts()
del app.ssh.connect  # Use the real shared-connection code, replacing only the network peer.
auth = []
prompts = []
server_threads = []
server_key = paramiko.RSAKey.generate(2048)
password = secrets.token_urlsafe(24)
app.ssh.credentials = SimpleNamespace(read=lambda profile: password if profile.id == host.id else None)
slow_transfers = threading.Event()


class Server(paramiko.ServerInterface):
    def check_auth_password(self, username, supplied):
        auth.append((username, supplied))
        return paramiko.AUTH_SUCCESSFUL if supplied == password else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_pty_request(self, *_args):
        return True

    def check_channel_shell_request(self, _channel):
        return True


class FileHandle(paramiko.SFTPHandle):
    def read(self, offset, length):
        if slow_transfers.is_set():
            sleep(0.005)
        return super().read(offset, length)

    def write(self, offset, data):
        if slow_transfers.is_set():
            sleep(0.005)
        return super().write(offset, data)


class Files(paramiko.SFTPServerInterface):
    def canonicalize(self, path):
        return posixpath.normpath("/" + path.lstrip("/"))

    def local(self, path):
        return remote / self.canonicalize(path).lstrip("/")

    def list_folder(self, path):
        try:
            return [paramiko.SFTPAttributes.from_stat(item.stat(), item.name)
                    for item in self.local(path).iterdir()]
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)

    def stat(self, path):
        try:
            return paramiko.SFTPAttributes.from_stat(self.local(path).stat())
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)

    lstat = stat

    def open(self, path, flags, _attrs):
        try:
            fd = os.open(self.local(path), flags | os.O_BINARY, 0o600)
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)
        handle = FileHandle(flags)
        if flags & os.O_WRONLY:
            handle.writefile = os.fdopen(fd, "wb")
        else:
            handle.readfile = os.fdopen(fd, "rb")
        return handle

    def rename(self, old, new):
        try:
            self.local(old).rename(self.local(new))
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)
        return paramiko.SFTP_OK

    def remove(self, path):
        self.local(path).unlink(missing_ok=True)
        return paramiko.SFTP_OK


def local_client(stack, _previous, profile, _key, stored_password, _prompt):
    client_side, server_side = socket.socketpair()
    server = paramiko.Transport(server_side)
    server.add_server_key(server_key)
    server.set_subsystem_handler("sftp", paramiko.SFTPServer, Files)

    def keep_channels():
        channels = []
        server.start_server(server=Server())
        while server.is_active():
            channel = server.accept(0.1)
            if channel is not None:
                channels.append(channel)

    thread = threading.Thread(target=keep_channels, daemon=True)
    server_threads.append(thread)
    thread.start()
    client = paramiko.SSHClient()
    client.get_host_keys().add(profile.address, server_key.get_name(), server_key)
    client.connect(profile.address, username=profile.user, password=stored_password, sock=client_side,
                   allow_agent=False, look_for_keys=False, timeout=5)
    stack.callback(server.close)
    stack.callback(client.close)
    return client


def wait_for(predicate):
    deadline = monotonic() + 6
    while monotonic() < deadline:
        pump(root, 0.05)
        if predicate():
            return True
    return False


app.ssh._connect_host = local_client
with patch("sftp_view.ask_ssh_prompt", side_effect=lambda *args: prompts.append(args)):
    App.terminal(app, host.id)
    pane = app.terminals[-1]
    results.check("terminal connects using the saved password", wait_for(lambda: pane.status.get().startswith("Ansluten"))
                  and auth == [(host.user, password)])
    menu = context_menu(app.host_list)
    app.host_menu(menu, host.id)
    menu.invoke(next(index for index, entry in enumerate(menu.entries) if entry.label == "Öppna filöverföring"))
    view = next(iter(app.file_views))
    results.check("the file view opens another channel on the existing login",
                  wait_for(lambda: view.connected) and len(auth) == 1 and not prompts, view.status.get())
    style = ttk.Style(root)
    progress_style = view.progress.cget("style")
    results.check("the transfer bar uses a green fill against a dark track",
                  style.lookup(progress_style, "background") == SUCCESS
                  and style.lookup(progress_style, "troughcolor") == WELL)
    view.open_entry(next(iter(view.entries.values())))
    results.check("opens a remote directory", wait_for(lambda: view.folder == "/docs"), view.status.get())
    with patch("sftp_view.filedialog.askopenfilenames", return_value=(str(local),)):
        view.upload()
    results.check("uploads a file and refreshes the listing",
                  wait_for(lambda: any(entry.filename == local.name for entry in view.entries.values()))
                  and (remote / "docs" / local.name).read_bytes() == local.read_bytes())
    upload_row = next(row for row, entry in view.entries.items() if entry.filename == local.name)
    view.tree.selection_set(upload_row)
    with patch("sftp_view.filedialog.asksaveasfilename", return_value=str(destination)):
        view.download()
    results.check("downloads a file", wait_for(lambda: not view.busy) and destination.read_bytes() == local.read_bytes())
    local.write_bytes(b"changed")
    with patch("sftp_view.filedialog.askopenfilenames", return_value=(str(local),)):
        view.upload()
    results.check("upload preserves an existing remote file",
                  wait_for(lambda: not view.busy) and "samma namn" in view.status.get()
                  and (remote / "docs" / local.name).read_bytes() == b"local report")

    extra = settings.parent / "extra.log"
    extra.write_text("example", encoding="utf-8")
    hidden = settings.parent / ".hidden"
    hidden.write_bytes(b"hidden")
    with patch("dialogs.askyesno", return_value=True) as confirm_drop:
        if os.name == "nt":
            # Send a Unicode DROPFILES payload to this fixture's own Tk window.
            import ctypes as ct
            import struct
            kernel = ct.windll.kernel32
            kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ct.c_void_p
            data = struct.pack("<5I", 20, 0, 0, 0, 1) + f"{extra}\0{hidden}\0\0".encode("utf-16-le")
            memory = ct.c_void_p(kernel.GlobalAlloc(0x42, len(data)))
            ct.memmove(kernel.GlobalLock(memory), data, len(data))
            kernel.GlobalUnlock(memory)
            user = ct.windll.user32
            user.GetAncestor.restype = ct.c_void_p
            hwnd = ct.c_void_p(user.GetAncestor(ct.c_void_p(view.winfo_id()), 2))
            user.SendMessageW(hwnd, 0x233, memory, 0)
            pump(root, 0.1)
        else:
            view.drop_files([extra, hidden])
        results.check("file drop asks for upload confirmation", confirm_drop.called, (app.errors, view.status.get()))
    results.check("queued uploads, including a hidden file",
                  wait_for(lambda: not view.busy) and (remote / "docs" / hidden.name).exists()
                  and all(e.filename != hidden.name for e in view.entries.values()))
    view.hidden.set(True)
    view.sort_by("size")
    results.check("sort by size including hidden files",
                  [e.st_size for e in view.entries.values()] == sorted(e.st_size for e in view.entries.values())
                  and any(e.filename == hidden.name for e in view.entries.values()))
    view.tree.focus_force()
    pump(root)
    view.tree.event_generate("<Control-a>")
    pump(root)
    results.check("select all visible files", len(view.selected_files()) == len(view.entries))
    view.clear_button.invoke()
    pump(root)
    results.check("clear disables both downloads", not view.selected_files()
                  and all(b.instate(["disabled"]) for b in (view.download_button, view.zip_button)))
    for row, entry in view.entries.items():
        if entry.filename in (extra.name, hidden.name):
            x, y, width, height = view.tree.bbox(row, "#0")
            y += height // 2
            x = next(i for i in range(x, x + width) if view.tree.identify_element(i, y).endswith("image"))
            view.tree.event_generate("<Button-1>", x=x, y=y)
            view.tree.event_generate("<ButtonRelease-1>", x=x, y=y)
            pump(root)
    results.check("two clicks select independent files", len(view.selected_files()) == 2
                  and "2 filer" in view.selection_info.cget("text"))
    zipped = settings.parent / "selected.zip"
    with patch("sftp_view.filedialog.asksaveasfilename", return_value=str(zipped)):
        view.zip_button.invoke()
    results.check("ZIP download completes", wait_for(lambda: not view.busy) and zipped.exists(), view.status.get())
    with zipfile.ZipFile(zipped) as archive:
        results.check("ZIP contains exactly the selected files", set(archive.namelist()) == {extra.name, hidden.name}
                      and all(archive.read(p.name) == p.read_bytes() for p in (extra, hidden)))
    batch = settings.parent / "batch"
    batch.mkdir()
    with patch("file_tools.filedialog.askdirectory", return_value=str(batch)):
        view.download()
    results.check("batch download", wait_for(lambda: not view.busy)
                  and all((batch / p.name).read_bytes() == p.read_bytes() for p in (extra, hidden)))
    with patch("file_tools.filedialog.askdirectory", return_value=str(batch)), patch("dialogs.showwarning") as warn:
        view.download()
        results.check("batch refuses existing paths", warn.called and not view.busy)
    with patch("dialogs.askyesno") as ask:
        view.delete_selected()
        results.check("no multi-delete", not ask.called)
    view.tree.selection_set(next(row for row, e in view.entries.items() if e.filename == extra.name))
    with patch.object(view, "preview") as preview:
        view.submit("preview", "/docs/extra.log")
        results.check("read-only preview", wait_for(lambda: not view.busy)
                      and preview.call_args.args == ("/docs/extra.log", "example"))
    with patch("dialogs.askyesno", return_value=False) as ask:
        view.delete_selected()
        results.check("cancel keeps the remote file", (remote / "docs" / extra.name).exists()
                      and "/docs/extra.log" in ask.call_args.args[1] and not view.busy)
    with patch("dialogs.askyesno", return_value=True):
        view.delete_selected()
        results.check("delete only the approved file", wait_for(lambda: not view.busy)
                      and not (remote / "docs" / extra.name).exists() and (remote / "docs" / hidden.name).exists())

    slow_transfers.set()
    large_data = bytes(range(256)) * 32768
    large = settings.parent / "large.bin"
    large.write_bytes(large_data)
    view.submit("upload", large, view.folder)
    results.check("large upload displays progress and total size",
                  # The worker may advance before the next Tk poll renders the counters.
                  wait_for(lambda: view.transfer is not None and view.transfer.snapshot()[0] > 0
                           and view.transfer.snapshot()[1] == len(large_data) and bool(view.transfer_panel.grid_info())
                           and "8,4 MB" in view.transfer_detail.get()
                           and "8 388 608 byte" in view.transfer_bytes))
    results.check("the file view shows measured speed and estimated time remaining",
                  wait_for(lambda: "/s" in view.transfer_timing.get() and "kvar" in view.transfer_timing.get()))
    view.pause_button.invoke()
    results.check("pause waits for a transfer checkpoint",
                  wait_for(lambda: view.transfer is not None and view.transfer.snapshot()[2] == "paused")
                  and view.pause_button.cget("text") == "Fortsätt")
    paused = view.transfer.snapshot()[0]
    pump(root, 0.2)
    results.check("the paused transfer stays at the same byte count",
                  view.transfer.snapshot()[0] == paused and not (remote / "docs" / large.name).exists())
    root.deiconify()
    app.host_marks.set(host.id, app.icons.get("warning", SUCCESS, size=14), "Resultat")
    results.check("the idle file-view icon sits beside the existing result mark",
                  wait_for(lambda: host.id in app.host_marks.badge_labels and host.id in app.host_marks.labels)
                  and app.host_marks.badge_labels[host.id].winfo_x() < app.host_marks.labels[host.id].winfo_x())
    view.pause_button.invoke()
    view.iconify()
    results.check("minimizing the file view shows its tab next to the connection summary",
                  wait_for(lambda: view in app.file_view_tabs)
                  and app.file_view_tabs[view].winfo_ismapped()
                  and app.file_tab_strip.master is app.session_label.master)
    results.check("the same upload finishes while minimized", wait_for(lambda: not view.busy)
                  and view.state() == "iconic" and (remote / "docs" / large.name).read_bytes() == large_data
                  and len(auth) == 1)
    app.file_view_tabs[view].invoke()
    results.check("the tab restores the same file view and disappears",
                  wait_for(lambda: view.state() == "normal" and view not in app.file_view_tabs)
                  and view.folder == "/docs" and len(auth) == 1)

    previous_zip = zipped.read_bytes()
    view.submit("zip", ["/docs/" + large.name], zipped)
    results.check("ZIP reports transfer progress", wait_for(lambda: view.transfer and view.transfer.snapshot()[0] > 0))
    view.cancel_transfer()
    results.check("cancel preserves existing ZIP", wait_for(lambda: not view.busy) and zipped.read_bytes() == previous_zip
                  and not list(zipped.parent.glob(".ssh-workflow-*")))
    resumable = settings.parent / "large-download.bin"
    resumable.write_bytes(b"existing destination")
    view.submit("download", f"/docs/{large.name}", resumable)
    view.iconify()
    results.check("a large download reports byte progress",
                  wait_for(lambda: view.transfer is not None and view.transfer.snapshot()[0] > 0))
    results.check("the minimized tab and server row show the same percentage and speed",
                  wait_for(lambda: view in app.file_view_tabs
                           and "% · " in app.host_marks.badge_labels[host.id].cget("text")
                           and "/s" in app.host_marks.badge_labels[host.id].cget("text")
                           and app.file_view_tabs[view].cget("text").endswith(
                               app.host_marks.badge_labels[host.id].cget("text").strip())))
    app.host_marks.badge_labels[host.id].event_generate("<Button-1>")
    results.check("clicking the server's transfer indicator restores the original window",
                  wait_for(lambda: view.state() == "normal" and view not in app.file_view_tabs))
    view.pause_button.invoke()
    results.check("the download can also pause",
                  wait_for(lambda: view.transfer is not None and view.transfer.snapshot()[2] == "paused"))
    view.cancel_button.invoke()
    results.check("cancelling while paused preserves the existing file and the SSH session",
                  wait_for(lambda: not view.busy) and "avbröts" in view.status.get()
                  and resumable.read_bytes() == b"existing destination" and view.connected and len(auth) == 1
                  and not list(resumable.parent.glob(".ssh-workflow-*")))

    cancelled_upload = settings.parent / "cancelled-upload.bin"
    cancelled_upload.write_bytes(large_data)
    view.submit("upload", cancelled_upload, view.folder)
    results.check("upload has started before cancellation",
                  wait_for(lambda: view.transfer is not None and view.transfer.snapshot()[0] > 0))
    view.cancel_button.invoke()
    results.check("cancelling an upload removes the remote partial file",
                  wait_for(lambda: not view.busy) and "avbröts" in view.status.get()
                  and not (remote / "docs" / cancelled_upload.name).exists()
                  and not list((remote / "docs").glob(".ssh-workflow-*")))

    slow_transfers.clear()
    view.submit("download", f"/docs/{large.name}", resumable)
    results.check("a new multi-block transfer succeeds without reconnecting after cancellation",
                  wait_for(lambda: not view.busy) and resumable.read_bytes() == large_data and len(auth) == 1)
    app.disconnect_host(host.id, terminal=pane)
    results.check("closing the terminal leaves the same file session alive",
                  wait_for(lambda: pane not in app.terminals) and view.connected)
    view.browse("..")
    results.check("file browsing works after the terminal closes", wait_for(lambda: view.folder == "/") and len(auth) == 1)
    view.destroy()
    results.check("last channel releases the connection", wait_for(lambda: not app.ssh.interactive))
    app.open_file_transfer(host.id)
    view = next(iter(app.file_views))
    results.check("standalone file transfer uses the saved password without a prompt",
                  wait_for(lambda: view.connected) and auth == [(host.user, password)] * 2 and not prompts)
    view.iconify()
    results.check("a minimized file view can also be restored from Windows",
                  wait_for(lambda: view in app.file_view_tabs))
    view.deiconify()
    results.check("restoring from Windows also removes its tab",
                  wait_for(lambda: view.state() == "normal" and view not in app.file_view_tabs))
    view.iconify()
    wait_for(lambda: view in app.file_view_tabs)
    view.destroy()
    results.check("closing a minimized file view removes its tab", view not in app.file_view_tabs)
    results.check("closing the last file view removes only the transfer indicator",
                  wait_for(lambda: host.id not in app.host_marks.badge_labels) and host.id in app.host_marks.labels)


extra_views = []
for index in range(3):
    extra_view = tk.Toplevel(root)
    extra_view.route_ids = (f"demo-{index}",)
    extra_view.transfer_summary = ""
    extra_view.title(f"Filer · demo-{index}")
    extra_views.append(extra_view)
    app.file_views.add(extra_view)
    pump(root, 0.05)
    extra_view.iconify()
    app.update_file_view_tab(extra_view)
results.check("multiple minimized views fit beside the connection summary",
              app.more_file_tabs.cget("text") == "+1" and bool(app.more_file_tabs.grid_info())
              and not app.file_view_tabs[extra_views[-1]].grid_info())
with patch("app.popup_menu") as show_menu:
    app.more_file_tabs.invoke()
    menu = show_menu.call_args.args[0]
    menu.invoke(0)
results.check("the overflow menu restores the remaining file view",
              extra_views[-1].state() == "normal" and not app.more_file_tabs.grid_info())
for extra_view in extra_views:
    app.file_view_closed(extra_view)
    extra_view.destroy()


def interrupted(*args, **kwargs):
    raise ConnectionError("simulated interruption")


reads = iter((b"incomplete",))


def partial_read(_size):
    return next(reads, None) or interrupted()


broken = SimpleNamespace(prefetch=lambda **_kwargs: None, read=partial_read)
try:
    download_file(SimpleNamespace(stat=lambda _: SimpleNamespace(st_mode=0o100644, st_size=10),
                                  open=lambda *_: nullcontext(broken)),
                  "/report.txt", destination, TransferProgress())
except ConnectionError:
    results.check("failed download preserves its destination and cleans the temporary file",
                  destination.read_bytes() == b"local report" and not list(destination.parent.glob(".ssh-workflow-*")))

removed = []


def missing(_path):
    raise FileNotFoundError()


try:
    upload_file(SimpleNamespace(lstat=missing, put=interrupted, remove=removed.append), local, "/docs", TransferProgress())
except ConnectionError:
    results.check("failed upload cleans only its temporary remote path",
                  len(removed) == 1 and removed[0].startswith("/docs/.ssh-workflow-"))

results.check("no UI errors", not app.errors, app.errors)
root.destroy()
for worker in server_threads:
    worker.join(timeout=2)
results.finish()
