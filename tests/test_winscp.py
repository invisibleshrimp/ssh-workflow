"""WinSCP menu, launch arguments and tunnel forwarding without an external server."""
import socket
from pathlib import Path
from queue import Queue
from threading import Event
from tkinter import Toplevel, ttk
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from fixture import PRIMARY, Results, make_sandbox, pump, start_app

from ssh_core import Host, route
from ui_actions import context_menu
from winscp import session_command


results = Results("winscp")
settings = make_sandbox("winscp")
root, app = start_app(settings)
executable = settings.parent / "Portable apps" / "WinSCP.exe"
executable.parent.mkdir()
executable.touch()


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


for tab in ("hosts", "books", "quick_actions"):
    app.show_sidebar_tab(tab)
    app.settings_button.invoke()
    dialog = next(child for child in root.winfo_children()
                  if isinstance(child, Toplevel) and child.title() == "Inställningar")
    buttons = {child.cget("text"): child for child in descendants(dialog) if isinstance(child, ttk.Button)}
    results.check(f"the sidebar gear opens the same modal settings from {tab}",
                  app.settings_button.cget("text") == "Inställningar" and dialog.grab_current() is dialog and
                  {"Allmänt", "Terminal", "Anslutningar", "Data och historik", "Stäng"} <= buttons.keys())
    if tab == "quick_actions":
        buttons["Anslutningar"].invoke()
        with patch("app.filedialog.askopenfilename", return_value=str(executable)) as picker:
            buttons["Välj WinSCP-program…"].invoke()
        results.check("choosing WinSCP keeps settings open and shows the saved path",
                      picker.call_args.kwargs["parent"] is dialog and
                      any(isinstance(child, ttk.Label) and child.cget("text") == str(executable)
                          for child in descendants(dialog)))
    buttons["Stäng"].invoke()
    results.check("closing settings releases the grab", not dialog.winfo_exists() and root.grab_current() is None)
root.destroy()
root, app = start_app(settings)
results.check("the chosen WinSCP path is remembered even without closing through the app",
              app.winscp_executable == executable)

with patch("app.filedialog.askopenfilename", return_value="") as cancelled:
    app.select_winscp_executable()
results.check("the picker starts at the saved path and cancel keeps it",
              cancelled.call_args.kwargs["initialdir"] == str(executable.parent) and app.winscp_executable == executable)

with patch("app.filedialog.askopenfilename", return_value=str(executable.with_name("Wrong.exe"))):
    try:
        app.select_winscp_executable()
    except ValueError:
        pass
    else:
        raise AssertionError("an invalid WinSCP path was accepted")
results.check("an invalid selection preserves the configured path", app.winscp_executable == executable)

direct = Host("demo-direct", "2001:db8::1", user="demo-user", port=2222)
command = session_command(Path("WinSCP.exe"), direct)
results.check("direct SFTP supports IPv6, the configured port and login",
              command[1] == "sftp://[2001:db8::1]:2222/" and "/username=demo-user" in command
              and "/newinstance" in command and not any("LogicalHostName" in arg for arg in command), command)

gateway = Host("demo-entry", "192.0.2.21", user="demo-user")
app.update_settings(app.hosts | {
    gateway.id: gateway,
    app.hosts[PRIMARY].jump: Host("demo-gateway", "192.0.2.1", jump=gateway.id),
}, app.books)
app.refresh_hosts()
chain = route(app.effective_hosts, PRIMARY)
target = chain[-1]
results.check("the test route has two jump hosts", len(chain) == 3)

launched = Queue()
opened = Queue()
exited = Event()


def launch(args):
    launched.put(args)
    return SimpleNamespace(poll=lambda: 0 if exited.is_set() else None)


def open_channel(kind, target_endpoint, origin, *, timeout):
    near, far = socket.socketpair()
    opened.put((kind, target_endpoint, origin, far))
    return near


transport = SimpleNamespace(is_active=lambda: True, open_channel=open_channel)
with patch.object(app.ssh.pool, "transport", return_value=transport) as hops, patch("winscp.subprocess.Popen", launch):
    menu = context_menu(app.host_list)
    app.host_menu(menu, PRIMARY)
    win_index = next(index for index, entry in enumerate(menu.entries) if entry.label == "Öppna i WinSCP")
    app.host_list.selection_set("demo-database")
    with patch("app.filedialog.askopenfilename") as choose_again:
        menu.invoke(win_index)
    args = launched.get(timeout=5)
    results.check("WinSCP launches using the saved path without asking again",
                  not choose_again.called and args[0] == str(executable), args)
    port = urlsplit(args[1]).port
    results.check("the clicked server wins and the app reuses the whole jump route",
                  hops.call_args.args[0] == chain[:-1] and f"/sessionname={PRIMARY}" in args
                  and f"LogicalHostName={target.address}:{target.port}" in args, args)
    results.check("the command uses an exclusive local tunnel endpoint and carries no passwords",
                  urlsplit(args[1]).hostname == "127.0.0.1" and all("password" not in arg.lower() for arg in args), args)
    with socket.create_connection(("127.0.0.1", port), timeout=5) as local:
        kind, endpoint, origin, far = opened.get(timeout=5)
        with far:
            far.settimeout(5)
            results.check("the tunnel is limited to the configured target",
                          kind == "direct-tcpip" and endpoint == (target.address, target.port)
                          and origin == local.getsockname(), (kind, endpoint, origin))
            local.sendall(b"upload")
            far.sendall(b"download")
            local.shutdown(socket.SHUT_WR)
            far.shutdown(socket.SHUT_WR)
            with far.makefile("rb") as uploaded, local.makefile("rb") as downloaded:
                both_directions = uploaded.read() == b"upload" and downloaded.read() == b"download"
            results.check("the tunnel carries traffic both ways and propagates EOF",
                          both_directions)
            exited.set()
    pump(root, 0.6)
    results.check("closing WinSCP releases its tunnel", not app.winscp_sessions, app.winscp_sessions)

replacement = settings.with_name("WinSCP.exe")
replacement.touch()
executable.unlink()
with patch("app.filedialog.askopenfilename", return_value=str(replacement)) as choose_replacement, \
        patch("app.WinSCPSession") as session:
    app.open_winscp(PRIMARY)
results.check("a moved WinSCP prompts for its new location",
              choose_replacement.called and session.call_args.args[0] == replacement
              and app.winscp_executable == replacement)

results.check("no UI errors", not app.errors, app.errors)
root.destroy()
results.finish()
