from __future__ import annotations

import base64
import hashlib
import socket
import subprocess
import threading
from getpass import getuser
from pathlib import Path

import paramiko

from i18n import tr
from ssh_session import ConnectionCancelled


LOOPBACK = "127.0.0.1"


def session_command(executable, host, tunnel_port=None, fingerprints=()):
    address = f"[{host.address}]" if ":" in host.address else host.address
    endpoint = f"{address}:{host.port}"
    destination = endpoint if tunnel_port is None else f"{LOOPBACK}:{tunnel_port}"
    command = [
        str(executable), f"sftp://{destination}/", "/newinstance",
        f"/username={host.user or getuser()}", f"/sessionname={host.id}",
    ]
    if host.identity:
        command.append(f"/privatekey={Path(host.identity).expanduser()}")
    if fingerprints:
        command.append("/hostkey=" + ";".join(fingerprints))
    command.extend(("/rawsettings", "Tunnel=off", "ProxyMethod=0"))
    if tunnel_port is not None:
        command.append(f"LogicalHostName={endpoint}")
    return command


def trusted_fingerprints(ssh, host):
    name = host.address if host.port == 22 else f"[{host.address}]:{host.port}"
    with ssh.lock:
        if not ssh.known_hosts.is_file():
            return ()
        keys = paramiko.HostKeys(str(ssh.known_hosts)).lookup(name)
    if not keys:
        return ()
    return tuple(base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode("ascii") for key in keys.values())


def relay_stream(source, destination, stop, finished):
    """Pump one direction, retaining unsent bytes across socket timeouts."""
    while not (stop.is_set() or finished.is_set()):
        try:
            data = source.recv(65536)
        except socket.timeout:
            continue
        if not data:
            destination.shutdown(socket.SHUT_WR)
            return
        pending = memoryview(data)
        while pending and not (stop.is_set() or finished.is_set()):
            try:
                count = destination.send(pending)
            except socket.timeout:
                continue
            if not count:
                raise ConnectionError(tr("Stängd tunnel"))
            pending = pending[count:]


class WinSCPSession:
    def __init__(self, executable, ssh, chain, events):
        self.executable = executable
        self.ssh = ssh
        self.chain = chain
        self.host = chain[-1]
        self.route_ids = tuple(host.id for host in chain)
        self.events = events
        self.stop = threading.Event()

    def start(self):
        threading.Thread(target=self.worker, daemon=True).start()

    def prompt(self, *details):
        answer = []
        done = threading.Event()
        self.events.put(("winscp_prompt", (self, details, answer, done)))
        while not done.wait(0.1):
            if self.stop.is_set():
                raise ConnectionCancelled()
        if self.stop.is_set():
            raise ConnectionCancelled()
        return answer[0]

    def worker(self):
        try:
            fingerprints = trusted_fingerprints(self.ssh, self.host)
            if len(self.chain) > 1:
                transport = self.ssh.pool.transport(self.chain[:-1], self.prompt, len(self.chain))
                if not self.stop.is_set():
                    self.serve(transport, fingerprints)
            elif not self.stop.is_set():
                self.launch(None, fingerprints)
        except ConnectionCancelled:
            self.events.put(("winscp_status", tr("WinSCP-anslutningen till {0} avbröts.", self.host.id)))
        except (OSError, EOFError, ValueError, paramiko.SSHException) as error:
            if not self.stop.is_set():
                self.events.put(("winscp_error", f"{self.host.id}\n\n{error}"))
        finally:
            self.stop.set()
            self.events.put(("winscp_done", self))

    def launch(self, port, fingerprints):
        process = subprocess.Popen(session_command(self.executable, self.host, port, fingerprints))
        self.events.put(("winscp_status", tr("Öppnade WinSCP för {0}.", self.host.id)))
        return process

    def serve(self, transport, fingerprints):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((LOOPBACK, 0))
            listener.listen()
            listener.settimeout(0.25)
            process = self.launch(listener.getsockname()[1], fingerprints)
            while not self.stop.is_set() and process.poll() is None:
                if not transport.is_active():
                    raise ConnectionError(tr("SSH-anslutningen till hoppservern bröts."))
                try:
                    client, origin = listener.accept()
                except socket.timeout:
                    continue
                threading.Thread(target=self.forward, args=(transport, client, origin), daemon=True).start()

    def forward(self, transport, client, origin):
        with client:
            try:
                channel = transport.open_channel(
                    "direct-tcpip", (self.host.address, self.host.port), origin, timeout=12,
                )
            except (OSError, EOFError, paramiko.SSHException) as error:
                if not self.stop.is_set():
                    self.events.put(("winscp_status", tr("WinSCP kunde inte nå {0} via hoppservern. {1}", self.host.id, error)))
                return
            with channel:
                client.settimeout(0.25)
                channel.settimeout(0.25)
                finished = threading.Event()

                def pump(source, destination):
                    try:
                        relay_stream(source, destination, self.stop, finished)
                    except (OSError, EOFError, paramiko.SSHException):
                        finished.set()

                upload = threading.Thread(target=pump, args=(client, channel), daemon=True)
                upload.start()
                try:
                    pump(channel, client)
                    upload.join()
                finally:
                    finished.set()
