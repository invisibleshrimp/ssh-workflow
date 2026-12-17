from __future__ import annotations

import re
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from getpass import getuser
from pathlib import Path
from threading import Condition, Event, Lock, RLock, Timer

import paramiko


from i18n import tr
class ConnectionCancelled(Exception):
    pass


class HostKeyError(paramiko.SSHException):
    pass


class HostKeyPolicy(paramiko.MissingHostKeyPolicy):
    def __init__(self, path, lock, host, prompt):
        self.path = path
        self.lock = lock
        self.host = host
        self.prompt = prompt

    def missing_host_key(self, client, hostname, key):
        if not self.prompt:
            raise HostKeyError(
                tr("Värdnyckeln för {0} är okänd. Öppna terminalen och verifiera den först.", self.host.id)
            )
        if not self.prompt("trust", self.host, key.get_name(), key.fingerprint):
            raise ConnectionCancelled()
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            keys = paramiko.HostKeys(str(self.path)) if self.path.is_file() else paramiko.HostKeys()
            existing = keys.lookup(hostname)
            if existing and existing.get(key.get_name()) != key:
                raise HostKeyError(tr("Värdnyckeln för {0} har ändrats.", self.host.id))
            if not existing:
                with self.path.open("a", encoding="utf-8") as file:
                    file.write(f"\n{hostname} {key.get_name()} {key.get_base64()}\n")


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str
    stderr: str


@dataclass
class InteractiveConnection:
    client: object
    stack: ExitStack
    users: int = 1


class SSH:
    def __init__(self, known_hosts, credentials, on_state=None):
        self.known_hosts = known_hosts
        self.credentials = credentials
        self.on_state = on_state
        self.lock = Lock()
        self.pool = ConnectionPool(self)
        self.interactive = {}
        self.connecting = set()
        self.connection_ready = Condition()

    @contextmanager
    def connect(self, chain, prompt=None):
        """Share the authenticated transport until the last interactive channel is closed."""
        key = pool_key(chain)
        with self.connection_ready:
            while key in self.connecting:
                self.connection_ready.wait()
            connection = self.interactive.get(key)
            if connection is not None and connection.client.get_transport().is_active():
                connection.users += 1
            else:
                connection = None
                self.connecting.add(key)
        if connection is None:
            try:
                with ExitStack() as stack:
                    client = self.interactive_client(stack, chain, prompt)
                    connection = InteractiveConnection(client, stack.pop_all())
                with self.connection_ready:
                    self.interactive[key] = connection
            finally:
                with self.connection_ready:
                    self.connecting.remove(key)
                    self.connection_ready.notify_all()
        try:
            yield connection.client
        finally:
            with self.connection_ready:
                connection.users -= 1
                close = connection.users == 0
                if close and self.interactive.get(key) is connection:
                    del self.interactive[key]
            if close:
                connection.stack.close()

    def interactive_client(self, stack, chain, prompt):
        # A workbook's held login can also serve terminal and file transfer channels.
        held = self.pool.borrow(chain)
        if held is not None:
            stack.callback(self.pool.release, chain, held)
            return BorrowedClient(held)
        previous = self.pool.transport(chain[:-1], prompt, len(chain)) if len(chain) > 1 else None
        return self.open_hop(stack, previous, chain[-1], len(chain) - 1, len(chain), prompt, object())

    def test_connection(self, chain, prompt, progress, *, password=None):
        """Check each hop with the supplied profile settings and close the test connections."""
        with ExitStack() as stack:
            previous = None
            for index, host in enumerate(chain):
                progress(host, index + 1, len(chain))
                is_target = index == len(chain) - 1
                try:
                    client = self.open_hop(
                        stack, previous, host, index, len(chain), prompt, object(),
                        password_override=password if is_target else None,
                    )
                except (OSError, EOFError, ValueError, paramiko.SSHException) as error:
                    if isinstance(error, HostKeyError):
                        category = tr("Värdnyckel")
                    elif isinstance(error, paramiko.ChannelException):
                        category = tr("Väg via hoppserver")
                    elif isinstance(error, (paramiko.AuthenticationException, FileNotFoundError, ValueError)):
                        category = tr("Inloggning")
                    elif isinstance(error, (OSError, EOFError)):
                        category = tr("Nätverk")
                    else:
                        category = tr("SSH-anslutning")
                    role = "server" if is_target else "hoppserver"
                    raise ValueError(f"{category} · {role} {host.id} ({host.address}:{host.port})\n{error}") from error
                previous = client.get_transport()

    def open_hop(self, stack, previous, host, index, length, prompt, session, *, password_override=None):
        if self.on_state:
            self.on_state(host, session, "connecting")
            stack.callback(self.on_state, host, session, None)
        password = self.credentials.read(host) if password_override is None else password_override
        key = self.private_key(host, prompt if password is None else None)
        try:
            client = self._connect_host(stack, previous, host, key, password, prompt)
        except paramiko.AuthenticationException as error:
            # Say which hop refused the login; with jump hosts this is otherwise invisible.
            hop = tr(" (hopp {0} av {1})", index + 1, length) if length > 1 else ""
            hint = "" if password is not None or host.identity or prompt else (
                tr(" Inget lösenord är sparat och ingen nyckelfil är angiven. Spara lösenordet med "
                "Lösenord… eller ange en SSH-nyckelfil för servern.")
            )
            raise paramiko.AuthenticationException(
                tr("Inloggningen till {0}{1} misslyckades: {2}.{3}", host.id, hop, error, hint)
            ) from error
        if self.on_state:
            self.on_state(host, session, "connected")
        return client

    def private_key(self, host, prompt):
        if not host.identity:
            return None
        path = Path(host.identity).expanduser()
        if not path.is_file():
            raise FileNotFoundError(tr("SSH-nyckeln för {0} finns inte: {1}", host.id, path))
        try:
            return paramiko.PKey.from_path(path)
        except (paramiko.PasswordRequiredException, TypeError):
            if not prompt:
                return None  # The SSH agent may already hold the unlocked key.
            passphrase = prompt("passphrase", host)
            if passphrase is None:
                raise ConnectionCancelled() from None
            try:
                return paramiko.PKey.from_path(path, password=passphrase.encode("utf-8"))
            except (OSError, ValueError, TypeError, paramiko.SSHException, paramiko.UnknownKeyType):
                raise ValueError(tr("Kunde inte låsa upp SSH-nyckeln för {0}.", host.id)) from None
        except (OSError, ValueError, paramiko.SSHException, paramiko.UnknownKeyType):
            raise ValueError(tr("Kunde inte läsa SSH-nyckeln för {0}.", host.id)) from None

    def _connect_host(self, stack, previous, host, key, password, prompt):
        # With a saved password and no key file, try the password before any agent or
        # default keys: some servers (for example hosting proxies) hang up when offered
        # a key they do not know. Keys and the agent are still tried if it is refused.
        password_first = password is not None and key is None and not host.identity
        while True:
            client = paramiko.SSHClient()
            stack.callback(client.close)
            with self.lock:
                if self.known_hosts.is_file():
                    client.load_host_keys(str(self.known_hosts))
            client.set_missing_host_key_policy(HostKeyPolicy(self.known_hosts, self.lock, host, prompt))

            tunnel = None
            if previous is not None:
                tunnel = previous.open_channel(
                    "direct-tcpip", (host.address, host.port), ("127.0.0.1", 0), timeout=12
                )
                stack.callback(tunnel.close)
            try:
                client.connect(
                    host.address, port=host.port, username=host.user or getuser(),
                    pkey=key, password=password, passphrase="", timeout=12, banner_timeout=12,
                    auth_timeout=15, channel_timeout=12, sock=tunnel,
                    look_for_keys=not host.identity and not password_first, allow_agent=not password_first,
                )
                client.get_transport().set_keepalive(15)
                return client
            except paramiko.BadHostKeyException as error:
                raise HostKeyError(
                    tr("Värdnyckeln för {0} stämmer inte med den sparade nyckeln.", host.id)
                ) from error
            except paramiko.SSHException as error:
                hung_up = "transport shut down or saw EOF" in str(error)
                if password_first and (hung_up or isinstance(error, paramiko.AuthenticationException)):
                    password_first = False
                    client.close()
                    if tunnel is not None:
                        tunnel.close()
                    continue
                if hung_up:
                    raise paramiko.AuthenticationException(
                        tr("{0} stängde anslutningen under inloggningen. Servern godtar troligen inte de SSH-nycklar som erbjöds. Spara lösenordet med Lösenord… eller ange rätt SSH-nyckelfil.", host.id)
                    ) from error
                can_prompt = isinstance(error, paramiko.AuthenticationException) or str(error) == "No authentication methods available"
                if not can_prompt or password is not None or not prompt:
                    raise
                client.close()
                if tunnel is not None:
                    tunnel.close()
                password = prompt("password", host)
                if password is None:
                    raise ConnectionCancelled()

    def open_run_channel(self, chain, prompt):
        """A session channel on the held login for ``chain``; a dead held login is replaced once."""
        transport = self.pool.transport(chain, prompt, len(chain), target=True)
        try:
            return transport.open_session(timeout=12)
        except (OSError, EOFError, paramiko.SSHException):
            # After sleep or a network drop a held login can look active but be broken.
            self.pool.drop(chain)
            transport = self.pool.transport(chain, prompt, len(chain), target=True)
            return transport.open_session(timeout=12)

    def run(self, chain, check, prompt=None):
        self.pool.touch(chain)
        with self.open_run_channel(chain, prompt) as channel:
            expired = Event()

            def cancel():
                expired.set()
                channel.close()

            timer = Timer(120, cancel)
            timer.daemon = True
            timer.start()
            try:
                # A terminal (TTY) like the interactive session, so servers with sudo
                # "requiretty" accept sudo. "dumb" keeps pagers and colours off, and the
                # wide width stops tools such as ps from cutting lines.
                channel.get_pty(term="dumb", width=1000, height=50)
                channel.exec_command(check.command())
                channel.shutdown_write()
                return read_result(channel, tty=True)
            except (OSError, EOFError, paramiko.SSHException):
                if not expired.is_set():
                    raise
                raise TimeoutError(tr("Körningen tog längre än 120 sekunder.")) from None
            finally:
                timer.cancel()
                self.pool.touch(chain)
                if expired.is_set():
                    raise TimeoutError(tr("Körningen tog längre än 120 sekunder."))


class BorrowedClient:
    """A held login lent to a terminal: it opens channels but is never closed by the borrower."""

    def __init__(self, transport):
        self.transport = transport

    def get_transport(self):
        return self.transport


def pool_key(chain):
    return tuple((host.id, host.address, host.port, host.user, host.identity) for host in chain)


class ConnectionPool:
    """Keep workbook targets and jump hosts logged in across runs.

    Jump hosts stay logged in until disconnected explicitly. Servers logged in as the
    target of a workbook run are closed after ``IDLE_LIMIT`` seconds without use, so
    consecutive runs reuse them while forgotten sessions do not stay open for days.
    """

    IDLE_LIMIT = 30 * 60

    def __init__(self, ssh):
        self.ssh = ssh
        self.lock = RLock()
        self.entries = {}
        self.hops = set()
        self.used = {}
        self.borrowed = {}

    def transport(self, chain, prompt, length, *, target=False):
        with self.lock:
            previous = None
            key = ()
            for index, host in enumerate(chain):
                key += ((host.id, host.address, host.port, host.user, host.identity),)
                if not target or index < len(chain) - 1:
                    self.hops.add(key)
                self.used[key] = time.monotonic()
                entry = self.entries.get(key)
                transport = entry[0].get_transport() if entry else None
                if transport is not None and transport.is_active():
                    previous = transport
                    continue
                if entry:
                    self._close(key)
                stack = ExitStack()
                try:
                    client = self.ssh.open_hop(stack, previous, host, index, length, prompt, object())
                except BaseException:
                    stack.close()
                    raise
                self.entries[key] = (client, stack)
                previous = client.get_transport()
            return previous

    def touch(self, chain):
        self.used[pool_key(chain)] = time.monotonic()

    def borrow(self, chain):
        """The held transport for exactly this chain, if logged in, marked as in use."""
        key = pool_key(chain)
        with self.lock:
            entry = self.entries.get(key)
            transport = entry[0].get_transport() if entry else None
            if transport is None or not transport.is_active():
                return None
            self.borrowed[key] = self.borrowed.get(key, 0) + 1
            self.used[key] = time.monotonic()
            return transport

    def release(self, chain, transport):
        key = pool_key(chain)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None and entry[0].get_transport() is transport:
                self.borrowed[key] = max(0, self.borrowed.get(key, 0) - 1)
                self.used[key] = time.monotonic()

    def drop(self, chain):
        with self.lock:
            key = pool_key(chain)
            if key in self.entries:
                self._close(key)

    def expire_idle(self, now=None):
        """Close run targets unused for IDLE_LIMIT seconds. Never waits for the lock; returns the closed ids."""
        if not self.lock.acquire(blocking=False):
            return []
        try:
            now = time.monotonic() if now is None else now
            closed = []
            for key in list(self.entries):
                if key in self.hops or self.borrowed.get(key):
                    continue
                if any(other != key and other[:len(key)] == key for other in self.entries):
                    continue  # Something is still tunnelled through it.
                if now - self.used.get(key, now) >= self.IDLE_LIMIT:
                    self._close(key)
                    closed.append(key[-1][0])
            return closed
        finally:
            self.lock.release()

    def held(self):
        return {key[-1][0] for key in self.entries.copy()}

    def _close(self, key):
        # Close everything tunnelled through this hop first.
        for other in sorted((k for k in list(self.entries) if k[:len(key)] == key), key=len, reverse=True):
            _client, stack = self.entries.pop(other)
            self.used.pop(other, None)
            self.borrowed.pop(other, None)
            try:
                stack.close()
            except Exception:  # noqa: BLE001 - a broken connection must still be forgotten
                pass

    def close_host(self, host_id, *, wait=True):
        """Disconnect a held host. Returns False if a login is in progress and ``wait`` is False."""
        if not self.lock.acquire(blocking=wait):
            return False
        try:
            for key in [k for k in self.entries if k[-1][0] == host_id]:
                if key in self.entries:
                    self._close(key)
            return True
        finally:
            self.lock.release()

    def close_all(self, *, wait=True):
        if not self.lock.acquire(blocking=wait):
            return False
        try:
            for key in sorted(self.entries, key=len):
                if key in self.entries:
                    self._close(key)
            return True
        finally:
            self.lock.release()


SUDO_PROMPT = re.compile(r"\[sudo\] (password|lösenord) f\S+ [^\n]*:\s*$", re.IGNORECASE)


class SudoPasswordRequired(ValueError):
    pass


def read_result(channel, tty=False):
    stdout = bytearray()
    stderr = bytearray()
    truncated = False
    output_limit = 2_000_000
    while True:
        received = False
        for ready, receive, target in (
            (channel.recv_ready, channel.recv, stdout),
            (channel.recv_stderr_ready, channel.recv_stderr, stderr),
        ):
            if ready():
                block = receive(32768)
                remaining = output_limit - len(stdout) - len(stderr)
                target.extend(block[:remaining])
                truncated |= len(block) > remaining
                received = True
        if tty and received and SUDO_PROMPT.search(stdout[-200:].decode("utf-8", errors="replace")):
            # Nobody can type into a workbook run, so stop instead of waiting for the timeout.
            channel.close()
            raise SudoPasswordRequired(
                tr("sudo frågade efter ett lösenord. Workbook-körningar kan inte svara på det; "
                "ge användaren sudo utan lösenord (NOPASSWD) för kommandot eller kör cellen i terminalen.")
            )
        if not received:
            if channel.exit_status_ready():
                break
            time.sleep(0.03)
    error_text = stderr.decode("utf-8", errors="replace")
    if truncated:
        error_text += tr("\n[Utskriften har kortats.]\n")
    output = stdout.decode("utf-8", errors="replace")
    if tty:
        # A terminal ends lines with CR LF; show them as ordinary lines.
        output = output.replace("\r\n", "\n")
    return Result(channel.recv_exit_status(), output, error_text)
