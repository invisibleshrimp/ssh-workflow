from __future__ import annotations

import ipaddress
import json
import re
import shlex
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path


from i18n import tr
def validate_login(user, identity):
    if not isinstance(user, str) or not re.fullmatch(r"[\w.@\\-]*", user):
        raise ValueError(tr("Ange ett giltigt SSH-användarnamn."))
    if not isinstance(identity, str) or re.search(r'[\x00-\x1f"%]', identity):
        raise ValueError(tr("Ange en giltig sökväg för SSH-nyckeln."))
    if identity and ("$" in identity or not Path(identity).expanduser().is_absolute()):
        raise ValueError(tr("SSH-nyckeln behöver en absolut sökväg."))


@dataclass(frozen=True)
class Host:
    id: str
    address: str
    user: str = ""
    port: int = 22
    identity: str = ""
    jump: str = ""
    folder: str | None = None

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip() or any(
            ord(char) < 32 for char in self.id
        ):
            raise ValueError(tr("Ange ett giltigt profilnamn."))
        if not isinstance(self.address, str) or not self.address or self.address.startswith("-"):
            raise ValueError(tr("Ange en giltig värdadress."))
        if ":" in self.address:
            if not re.fullmatch(r"[a-zA-Z0-9._:%-]+", self.address):
                raise ValueError(tr("Ange en giltig IPv6-adress."))
            ipaddress.IPv6Address(self.address)
        elif not re.fullmatch(r"[a-zA-Z0-9_.-]+", self.address):
            raise ValueError(tr("Värdadressen får bara vara ett värdnamn eller en IP-adress."))
        validate_login(self.user, self.identity)
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError(tr("Porten måste vara mellan 1 och 65535."))
        if not isinstance(self.jump, str):
            raise ValueError(tr("Ange ett giltigt namn på hoppserverns profil."))
        if self.folder is not None and not valid_folder_path(self.folder):
            raise ValueError(tr("Ange en giltig mappsökväg."))


@dataclass(frozen=True)
class EffectiveHost(Host):
    configured_user: str = ""


@dataclass(frozen=True)
class FolderAuth:
    user: str = ""
    identity: str = ""
    enabled: bool = False
    override: bool = False

    def __post_init__(self):
        validate_login(self.user, self.identity)
        if type(self.enabled) is not bool or type(self.override) is not bool:
            raise ValueError(tr("Mappens inloggningsinställningar är ogiltiga."))


@dataclass(frozen=True)
class Check:
    number: int
    source: str
    selectors: tuple[str, ...] = ()
    interpreter: str = ""
    unsupported: str = ""

    @property
    def title(self):
        first_line = next((line.strip() for line in self.source.splitlines() if line.strip()), "")
        return tr("Cell {0} · {1}", self.number, first_line[:80])

    def matches(self, host_id):
        if not self.selectors:
            return True
        matches = []
        for selector in self.selectors:
            pattern = re.fullmatch(r"/(.+)/([a-z]*)", selector)
            if pattern:
                expression, flags = pattern.groups()
                if not set(flags) <= set("ims"):
                    raise ValueError(tr("Cell {0} använder regexflaggor som appen saknar stöd för.", self.number))
                options = sum(flag for name, flag in (("i", re.I), ("m", re.M), ("s", re.S)) if name in flags)
                matches.append(re.search(expression, host_id, options) is not None)
            else:
                matches.append(selector == host_id)
        return any(matches)

    def command(self):
        return f"{self.interpreter} {shlex.quote(self.source)}" if self.interpreter else self.source


def read_json(path, *, jsonc=False):
    data = path.read_text(encoding="utf-8-sig")
    if jsonc:
        tokens = r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/'
        data = re.sub(tokens, lambda match: match[0] if match[0].startswith('"') else " ", data)
        data = re.sub(
            r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
            lambda match: match[0] if match[0].startswith('"') else "",
            data,
        )
    return json.loads(data)


def valid_folder_path(path):
    return isinstance(path, str) and (
        not path or all(part and all(ord(char) >= 32 for char in part) for part in path.split("/"))
    )


def import_hosts(path, *, with_folders=False):
    document = read_json(path, jsonc=True)
    records = document.get("hosts", document.get("ssh-connect.hosts")) if isinstance(document, dict) else None
    if not isinstance(records, list):
        raise ValueError(tr("Filen behöver en lista med hosts eller ssh-connect.hosts."))
    by_id = {}
    for entry in records:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"].strip():
            raise ValueError(tr("Varje post i värdlistan behöver ett id."))
        if entry["id"] in by_id:
            raise ValueError(tr("Värdlistan har ett dubblerat id: {0}.", entry['id']))
        by_id[entry["id"]] = entry
    workspace = path.parent.parent if path.parent.name.lower() == ".vscode" else path.parent
    hosts = {}
    for host_id, entry in by_id.items():
        if not entry.get("host"):
            continue
        parts = host_id.split("/")
        inherited = {}
        jump = ""
        for length in range(1, len(parts)):
            prefix = "/".join(parts[:length])
            ancestor = by_id.get(prefix, {})
            if ancestor.get("host"):
                jump = prefix
            else:
                inherited.update(ancestor)
        inherited.update(entry)
        identity = inherited.get("privateKey") or ""
        if identity:
            if not isinstance(identity, str):
                raise ValueError(tr("SSH-nyckelns sökväg måste vara text i {0}.", host_id))
            identity = identity.replace("$" + "{workspaceFolder}", str(workspace)).replace(
                "$" + "{workspaceFolderBasename}", workspace.name
            )
            key_path = Path(identity).expanduser()
            identity = str(key_path if key_path.is_absolute() else workspace / key_path)
        hosts[host_id] = Host(
            host_id, entry["host"], inherited.get("username") or "", inherited.get("port", 22), identity, jump
        )
    result = hosts, sum(bool(entry.get("password")) for entry in records)
    if not with_folders:
        if not hosts:
            raise ValueError(tr("Filen innehåller inga SSH-värdar."))
        return result

    folders = set()
    for entry_id, entry in by_id.items():
        if entry.get("host"):
            continue
        anchor = ""
        prefix = entry_id.rpartition("/")[0]
        while prefix and prefix not in hosts:
            prefix = prefix.rpartition("/")[0]
        if prefix:
            anchor = prefix
        relative = entry_id[len(anchor) + 1:] if anchor else entry_id
        path = "/".join(part for part in relative.split("/") if part)
        if path and valid_folder_path(path):
            folders.add((anchor, path))
    if not hosts and not folders:
        raise ValueError(tr("Filen innehåller inga SSH-värdar eller mappar."))
    return (*result, folders)


def load_checks(path):
    return parse_checks(read_json(path))


def load_description(path):
    """The workbook's description: the text of its first markdown cell, without markdown marks.

    Returns the lines, or an empty list when the workbook has no text cell.
    """
    try:
        cells = read_json(path)
    except (OSError, ValueError):
        return []
    if not isinstance(cells, list):
        return []
    for cell in cells:
        if isinstance(cell, dict) and cell.get("kind") == 1 and isinstance(cell.get("value"), str):
            lines = []
            for line in cell["value"].replace("\r\n", "\n").splitlines():
                line = re.sub(r"^\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+)", "", line).strip()
                line = re.sub(r"(\*\*|__|`)", "", line)
                if line:
                    lines.append(line)
            if lines:
                return lines
    return []


def parse_checks(cells):
    if not isinstance(cells, list):
        raise ValueError(tr("En .sshbook behöver innehålla en JSON-lista med celler."))
    interpreters = {"python": "python -c", "perl": "perl -e", "javascript": "node -e", "php": "php -r"}
    checks = []
    for number, cell in enumerate(cells, 1):
        if not isinstance(cell, dict) or cell.get("kind") not in (1, 2):
            raise ValueError(tr("Cell {0} har ett ogiltigt format.", number))
        if cell["kind"] == 1:
            continue
        source = cell.get("value")
        if not isinstance(source, str):
            raise ValueError(tr("Cell {0} saknar körbar text.", number))
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        selectors = ()
        interpreter = ""
        unsupported = ""
        if source.startswith("#@"):
            line, _, source = source.partition("\n")
            selectors = tuple(target.strip() for target in line[2:].split("@") if target.strip())
            if not selectors:
                raise ValueError(tr("Cell {0} har en tom värdregel.", number))
        if source.startswith("#!"):
            line, _, source = source.partition("\n")
            interpreter = line[2:].strip()
        if not source.strip():
            continue
        language = cell.get("language")
        metadata = cell.get("metadata") or {}
        if not isinstance(metadata, dict):
            raise ValueError(tr("Cell {0} har ogiltig metadata.", number))
        if metadata.get("runLocation") == "client" and language == "javascript":
            unsupported = tr("Lokalt JavaScript från VS Code-tillägget kräver kompatibilitetsstöd.")
        elif "{{output}}" in source:
            unsupported = tr("Cellen använder tidigare cellresultat, vilket ännu saknar stöd.")
        elif language == "plaintext" and not interpreter:
            unsupported = tr("Textcellen behöver en interpreter angiven med #!.")
        elif language not in {"shellscript", "plaintext", *interpreters} and not interpreter:
            unsupported = tr("Cellspråket {0} saknar stöd.", language)
        checks.append(Check(number, source, selectors, interpreter or interpreters.get(language, ""), unsupported))
    return checks


def load_settings(path, *, with_folders=False, with_folder_auth=False):
    data = read_json(path) if path.is_file() else {"hosts": [], "books": []}
    profiles = [Host(**item) for item in data["hosts"]]
    hosts = {host.id: host for host in profiles}
    books = {Path(item["path"]): bool(item["in_suite"]) for item in data["books"]}
    if not (with_folders or with_folder_auth):
        return hosts, books

    folders = set()
    folder_auth = {}
    for item in data.get("folders", []):
        anchor, path = item["jump"], item["path"]
        if not isinstance(anchor, str) or not path or not valid_folder_path(path):
            raise ValueError(tr("Inställningsfilen innehåller en ogiltig mapp."))
        if not anchor or anchor in hosts:
            folder = (anchor, path)
            folders.add(folder)
            if with_folder_auth and "auth" in item:
                folder_auth[folder] = FolderAuth(**item["auth"])
    if with_folder_auth:
        return hosts, books, folders, folder_auth
    return hosts, books, folders


def save_settings(
    path, hosts, books, *, folders=(), folder_auth=None, assignments=None, order=None, expectations=None,
    book_categories=None, item_icons=None, book_risks=None,
):
    """Write settings. ``assignments`` (server assignments for workbooks/cells) is kept as-is when None."""
    folder_auth = folder_auth or {}
    previous = {}
    if path.is_file():
        try:
            previous = read_json(path)
        except (OSError, ValueError):
            previous = {}
        assignments = previous.get("assignments") if assignments is None else assignments
        order = previous.get("order") if order is None else order
        expectations = previous.get("expectations") if expectations is None else expectations
        book_categories = previous.get("book_categories") if book_categories is None else book_categories
        item_icons = previous.get("item_icons") if item_icons is None else item_icons
    folder_records = []
    for anchor, folder in sorted(folders):
        record = {"jump": anchor, "path": folder}
        if (anchor, folder) in folder_auth:
            record["auth"] = asdict(folder_auth[(anchor, folder)])
        folder_records.append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "hosts": [asdict(host) for host in hosts.values()],
        "books": [{"path": str(book), "in_suite": included} for book, included in books.items()],
        "folders": folder_records,
    }
    if assignments:
        data["assignments"] = assignments
    if order:
        data["order"] = order
    if expectations:
        data["expectations"] = expectations
    if book_categories:
        data["book_categories"] = book_categories
    if book_risks is None:
        book_risks = previous.get("book_risks")
    if book_risks:
        data["book_risks"] = book_risks
    if item_icons:
        data["item_icons"] = item_icons
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        temp_path = Path(handle.name)
        try:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        except Exception:
            handle.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def load_order(path):
    """The user's own order of servers and folders in the tree; unknown entries are skipped."""
    try:
        data = read_json(path).get("order", []) if path.is_file() else []
    except (OSError, ValueError, AttributeError):
        return []
    order = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and isinstance(item.get("server"), str):
            order.append(("server", item["server"]))
        elif isinstance(item, dict) and isinstance(item.get("folder"), list) and len(item["folder"]) == 2 \
                and all(isinstance(part, str) for part in item["folder"]):
            order.append(("folder", item["folder"][0], item["folder"][1]))
    return order


def dump_order(order):
    return [{"server": key[1]} if key[0] == "server" else {"folder": [key[1], key[2]]} for key in order]


def route(hosts, host_id):
    visited = set()
    chain = []
    while host_id:
        if host_id in visited:
            raise ValueError(tr("En hoppserverkedja går i cirkel vid {0}.", host_id))
        if host_id not in hosts:
            raise ValueError(tr("Hoppservern {0} finns inte i värdlistan.", host_id))
        visited.add(host_id)
        host = hosts[host_id]
        chain.append(host)
        host_id = host.jump
    return list(reversed(chain))
