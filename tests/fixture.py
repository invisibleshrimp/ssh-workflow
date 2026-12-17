"""Shared test setup: sandbox data, a guarded app instance and simple checks.

Every test runs against its own copy of fixture settings under tests/.sandbox (never the real
%LOCALAPPDATA%). SSH, terminals and error dialogs are blocked unless a test replaces them on
purpose, so nothing can connect to a server or pop up on the screen.
"""
from __future__ import annotations

import faulthandler
import json
import os
import shutil
import sys
import time
from pathlib import Path

# A test that hangs (for example on a dialog) prints where it stopped and exits instead of waiting forever.
faulthandler.dump_traceback_later(int(os.environ.get("TEST_TIMEOUT", "120")), exit=True)
sys.stdout.reconfigure(line_buffering=True)

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
SANDBOX = Path(__file__).resolve().parent / ".sandbox"
sys.path.insert(0, str(SRC))

PRIMARY = "demo-gateway/demo-node-primary"
BACKUP = "demo-gateway/demo-node-backup"
JUMP = "demo-gateway"

CELLS = [
    {"kind": 1, "language": "markdown", "value": "# Daglig kontroll\nKör varje morgon.", "metadata": {}},
    {"kind": 2, "language": "shellscript", "metadata": {}, "value":
        "#@ /^(prod|stage)-(app|web|db)[0-9]+\\.example$/i @ demo-gateway/demo-node-primary\n"
        "# Kontrollera diskutrymme på alla filsystem\n"
        "df -hP | awk 'NR>1 && $5+0 > 80 {print $6 \" \" $5}'\nexit 0"},
    {"kind": 2, "language": "shellscript", "metadata": {}, "value":
        "# Verifiera att demotjänsten körs\nps -ef | grep -E 'demo_worker|demo_supervisor' | grep -v grep"},
    {"kind": 2, "language": "shellscript", "metadata": {}, "value": "uptime"},
    {"kind": 2, "language": "python", "metadata": {}, "value": "# Python-version\nimport sys; print(sys.version)"},
    {"kind": 2, "language": "plaintext", "metadata": {}, "value": "# Utan interpreter\necho hej"},
]
HOSTS = [
    {"id": "demo-gateway", "address": "192.0.2.1", "user": "ops", "port": 22, "identity": "", "jump": "", "folder": "Exempel/Produktion"},
    {"id": PRIMARY, "address": "192.0.2.11", "user": "", "port": 22, "identity": "", "jump": "demo-gateway", "folder": "Demo/Backend"},
    {"id": BACKUP, "address": "192.0.2.12", "user": "", "port": 22, "identity": "", "jump": "demo-gateway", "folder": "Demo/Backend"},
    {"id": "demo-web", "address": "198.51.100.5", "user": "admin", "port": 22, "identity": "", "jump": "", "folder": "Exempel/Produktion/Webb"},
    {"id": "demo-database", "address": "198.51.100.9", "user": "demo-user", "port": 22, "identity": "", "jump": "", "folder": "Exempel/Produktion"},
    {"id": "demo-lab", "address": "203.0.113.50", "user": "root", "port": 2222, "identity": "", "jump": "", "folder": "Labb"},
    {"id": "demo-standalone", "address": "203.0.113.4", "user": "", "port": 22, "identity": "", "jump": "", "folder": ""},
]
FOLDERS = [
    {"jump": "", "path": "Exempel/Produktion/Webb"}, {"jump": "", "path": "Labb"}, {"jump": "", "path": "Exempel/Test"},
    {"jump": "demo-gateway", "path": "Demo/Backend"},
]


def make_sandbox(name, *, quick_actions=None):
    """Fresh app data folder for one test; returns the settings.json path."""
    appdir = SANDBOX / name / "SSHConnectStandalone"
    if appdir.parent.exists():
        shutil.rmtree(appdir.parent)
    appdir.mkdir(parents=True)
    daily = appdir / "Daily check - Exempel produktion.sshbook"
    daily.write_text(json.dumps(CELLS, ensure_ascii=False, indent=2), encoding="utf-8")
    short = appdir / "Kort.sshbook"
    short.write_text(json.dumps([{"kind": 2, "language": "shellscript", "metadata": {}, "value": "hostname"}]),
                     encoding="utf-8")
    other = appdir / "Månadsrapport.sshbook"
    other.write_text(json.dumps([{"kind": 2, "language": "shellscript", "metadata": {}, "value": "date"}]),
                     encoding="utf-8")
    settings = appdir / "settings.json"
    settings.write_text(json.dumps({
        "hosts": HOSTS,
        "books": [{"path": str(daily), "in_suite": True}, {"path": str(short), "in_suite": False},
                  {"path": str(other), "in_suite": False}],
        "folders": FOLDERS,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    if quick_actions is not None:
        (appdir / "quick_actions.json").write_text(json.dumps(quick_actions, ensure_ascii=False), encoding="utf-8")
    os.environ["LOCALAPPDATA"] = str(appdir.parent)
    return settings


class Guard(Exception):
    pass


def start_app(settings, *, visible=False, geometry="1200x760+20+20"):
    """An App on the sandbox settings with SSH, terminals and dialogs blocked."""
    import tkinter as tk

    import dialogs
    from app import App

    errors = []
    root = tk.Tk()
    if not visible:
        root.withdraw()
    application = App(root, settings)
    root.geometry(geometry)
    root.report_callback_exception = lambda kind, value, tb: errors.append(f"{kind.__name__}: {value}")
    # Questions answer yes; errors and notices are recorded instead of shown.
    dialogs.askyesno = lambda *a, **k: True
    dialogs.showinfo = lambda *a, **k: None
    dialogs.showerror = lambda title, message, **k: errors.append(f"{title}: {message}")
    application.terminal = lambda *a, **k: errors.append("terminal opened")

    def no_ssh(*_args, **_kwargs):
        raise Guard("SSH used in a test")

    application.ssh.run = no_ssh
    application.ssh.connect = no_ssh
    application.ssh.pool.transport = no_ssh
    application.errors = errors
    pump(root, 0.6)
    return root, application


class FakeChannel:
    """A session channel that returns ``output`` and exits with ``code``."""

    def __init__(self, output=b"ok\r\n", code=0):
        self.chunks = [output] if output else []
        self.code = code
        self.pty = None
        self.command = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get_pty(self, **options):
        self.pty = options

    def exec_command(self, command):
        self.command = command

    def shutdown_write(self):
        pass

    def recv_ready(self):
        return bool(self.chunks)

    def recv(self, _size):
        return self.chunks.pop(0)

    def recv_stderr_ready(self):
        return False

    def recv_stderr(self, _size):
        return b""

    def exit_status_ready(self):
        return True

    def recv_exit_status(self):
        return self.code

    def close(self):
        pass


class FakeTransport:
    def __init__(self, host_id, outputs):
        self.host_id = host_id
        self.outputs = outputs
        self.active = True
        self.broken = False
        self.channels = []

    def is_active(self):
        return self.active

    def open_session(self, timeout=None):
        if self.broken:
            raise EOFError("dead connection")
        output, code = self.outputs.get(self.host_id, (b"ok\r\n", 0))
        channel = FakeChannel(output, code)
        self.channels.append(channel)
        return channel

    def open_channel(self, *args, **kwargs):
        return None

    def close(self):
        self.active = False


class FakeNetwork:
    """Replaces only the network login of an SSH object; pooling, prompts and runs stay real."""

    def __init__(self, ssh, *, otp_host=None, outputs=None):
        self.logins = []
        self.transports = {}
        self.otp_host = otp_host
        self.next_code = "111111"
        self.outputs = outputs or {}
        for name in ("run", "connect"):
            ssh.__dict__.pop(name, None)
        ssh.pool.__dict__.pop("transport", None)
        ssh.credentials.read = lambda host, **kwargs: None
        ssh.private_key = lambda host, prompt: None
        ssh._connect_host = self.connect_host

    def connect_host(self, stack, previous, host, key, password, prompt):
        from ssh_session import ConnectionCancelled

        import paramiko

        if host.id == self.otp_host:
            code = prompt("password", host)
            if code is None:
                raise ConnectionCancelled()
            if code != self.next_code:
                raise paramiko.AuthenticationException("Authentication failed")
            self.next_code = str(int(self.next_code) + 111111)
        self.logins.append(host.id)
        transport = FakeTransport(host.id, self.outputs)
        self.transports.setdefault(host.id, []).append(transport)
        stack.callback(transport.close)

        class Client:
            def get_transport(self):
                return transport

            def close(self):
                transport.close()

        return Client()


def pump(root, seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def wait_idle(root, application, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        pump(root, 0.05)
        if not application.busy:
            return


class Results:
    def __init__(self, name):
        self.name = name
        self.passed = 0
        self.failed = []

    def check(self, label, condition, detail=""):
        if condition:
            self.passed += 1
            print(f"  PASS {label}")
        else:
            self.failed.append(label)
            print(f"  FAIL {label}" + (f"  -> {detail}" if detail != "" else ""))

    def finish(self):
        total = self.passed + len(self.failed)
        print(f"{self.name}: {self.passed}/{total} passed")
        sys.exit(1 if self.failed else 0)
