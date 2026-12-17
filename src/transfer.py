"""Move servers, workbooks and quick actions between installations in one file.

The file is plain JSON. It never holds passwords: those stay in each machine's credential
store. Key files are referred to by path, as in the settings, and are not copied.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from i18n import tr
import item_icons
from assignments import Assignment, Assignments, dump_targets, load_targets
from expectations import Rule, Rules
from host_tree import server_rows
from quick_actions import QuickAction, format_parameters, parse_parameters
from ssh_core import FolderAuth, Host, parse_checks, valid_folder_path

FORMAT = "ssh-workflow-export"
VERSION = 1
EXTENSION = ".sshexport"
PARTS = ("servers", "books", "quick_actions")
PART_NAMES = {"servers": "Servrar", "books": "Arbetsböcker", "quick_actions": "Snabbåtgärder"}
PICTURE_LIMIT = 2 * 1024 * 1024
BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass
class Installation:
    """Everything one installation keeps that can be moved to another."""
    hosts: dict
    books: dict
    folders: set
    folder_auth: dict
    assignments: Assignments
    order: list
    expectations: Rules
    book_categories: dict
    item_icons: dict
    quick_actions: list


@dataclass
class Outcome:
    """What an import did, per part: added, replaced and skipped names."""
    added: dict = field(default_factory=lambda: {part: [] for part in PARTS})
    replaced: dict = field(default_factory=lambda: {part: [] for part in PARTS})
    skipped: dict = field(default_factory=lambda: {part: [] for part in PARTS})
    book_files: dict = field(default_factory=dict)  # path -> cells to write
    pictures: dict = field(default_factory=dict)  # "file:<hash>.png" -> PNG bytes to save

    def summary(self):
        lines = []
        for part in PARTS:
            counts = [
                f"{len(names)} {word}" for names, word in (
                    (self.added[part], "nya"), (self.replaced[part], "ersatta"), (self.skipped[part], "fanns redan"),
                ) if names
            ]
            if counts:
                lines.append(f"{PART_NAMES[part]}: {', '.join(counts)}")
        return lines


def known_folders(hosts, folders):
    return {row.folder for row in server_rows(hosts, folders).values() if row.folder}


def _pictures(names):
    result = {}
    for name in sorted({name for name in names if name and name.startswith("file:")}):
        try:
            data = (item_icons.user_icon_dir() / name[5:]).read_bytes()
        except OSError:
            continue
        result[name] = base64.b64encode(data).decode("ascii")
    return result


def export_bundle(inst, parts, *, books=None, read_cells=None):
    """The file contents for ``parts``; ``books`` limits which workbooks go along."""
    read_cells = read_cells or (lambda path: json.loads(Path(path).read_text(encoding="utf-8-sig")))
    data = {"format": FORMAT, "version": VERSION, "created": datetime.now().isoformat(timespec="seconds")}
    pictures = []
    if "servers" in parts:
        icons = {key: value for key, value in inst.item_icons.items() if key[0] in ("server", "folder")}
        data["servers"] = {
            "hosts": [asdict(host) for host in inst.hosts.values()],
            "folders": [
                {"jump": anchor, "path": path, **(
                    {"auth": asdict(inst.folder_auth[(anchor, path)])} if (anchor, path) in inst.folder_auth else {})}
                for anchor, path in sorted(inst.folders)
            ],
            "order": [{"server": key[1]} if key[0] == "server" else {"folder": [key[1], key[2]]} for key in inst.order],
            "icons": item_icons.dump_item_icons(icons),
        }
        pictures.extend(icon for icon, _color in icons.values())
    if "books" in parts:
        records = []
        for book, in_suite in inst.books.items():
            if books is not None and book not in books:
                continue
            key = str(book)
            icon = inst.item_icons.get(("book", key))
            records.append({
                "name": book.stem,
                "cells": read_cells(book),
                "in_suite": in_suite,
                "category": inst.book_categories.get(key, ""),
                "icon": list(icon) if icon else None,
                "assignments": [
                    {"cell": item.cell, "fingerprint": item.fingerprint, "targets": dump_targets(item.targets)}
                    for item in inst.assignments.items if item.book == key
                ],
                "expectations": [
                    {"cell": item.cell, "fingerprint": item.fingerprint, "fail_if": list(item.fail),
                     "require": list(item.require)}
                    for item in inst.expectations.items if item.book == key
                ],
            })
            if icon:
                pictures.append(icon[0])
        data["books"] = records
    if "quick_actions" in parts:
        data["quick_actions"] = [
            {
                "title": action.title, "source": action.source, "parameters": format_parameters(action.parameters),
                "targets": dump_targets(action.targets), "empty_is_no_match": action.empty_is_no_match,
                "category": action.category, "icon": action.icon, "color": action.color,
            }
            for action in inst.quick_actions
        ]
        pictures.extend(action.icon for action in inst.quick_actions)
    data["pictures"] = _pictures(pictures)
    return data


def write_bundle(path, data):
    path = Path(path)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp") as file:
        staged = Path(file.name)
    try:
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _icon(value):
    if isinstance(value, list) and len(value) == 2 and item_icons.valid_icon(value[0]) and isinstance(value[1], str):
        return (value[0], value[1] if value[1] in item_icons.COLORS else "")
    return None


def _patterns(value):
    return tuple(item for item in value if isinstance(item, str) and item.strip()) if isinstance(value, list) else ()


@dataclass(frozen=True)
class Bundle:
    """A read and checked export file."""
    hosts: tuple = ()
    folders: tuple = ()  # (anchor, path, FolderAuth | None)
    order: tuple = ()
    icons: dict = field(default_factory=dict)
    books: tuple = ()  # dicts: name, cells, in_suite, category, icon, assignments, expectations
    quick_actions: tuple = ()
    pictures: dict = field(default_factory=dict)
    created: str = ""

    def parts(self):
        return [part for part, items in (
            ("servers", self.hosts or self.folders), ("books", self.books), ("quick_actions", self.quick_actions),
        ) if items]

    def counts(self):
        return {"servers": len(self.hosts), "books": len(self.books), "quick_actions": len(self.quick_actions)}


def read_bundle(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ValueError(tr("Filen är inte en export från SSH Workflow.")) from error
    except json.JSONDecodeError as error:
        raise ValueError(tr("Filen är inte giltig JSON: {0}", error)) from error
    return parse_bundle(data)


def parse_bundle(data):
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(tr("Filen är inte en export från SSH Workflow."))
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise ValueError(tr("Filen kommer från en nyare version av SSH Workflow. Uppdatera programmet först."))
    hosts, folders, order, icons = [], [], [], {}
    servers = data.get("servers")
    if servers is not None:
        if not isinstance(servers, dict):
            raise ValueError(tr("Filen har en ogiltig serverdel."))
        for item in servers.get("hosts", []):
            if not isinstance(item, dict):
                raise ValueError(tr("Filen innehåller en ogiltig server."))
            try:
                hosts.append(Host(**item))
            except TypeError as error:
                raise ValueError(tr("Filen innehåller en ogiltig server.")) from error
        for item in servers.get("folders", []):
            if not isinstance(item, dict) or not isinstance(item.get("jump"), str) or not isinstance(
                    item.get("path"), str) or not item["path"] or not valid_folder_path(item["path"]):
                raise ValueError(tr("Filen innehåller en ogiltig mapp."))
            auth = None
            if "auth" in item:
                try:
                    auth = FolderAuth(**item["auth"])
                except TypeError as error:
                    raise ValueError(tr("Filen innehåller en ogiltig mappinloggning.")) from error
            folders.append((item["jump"], item["path"], auth))
        for item in servers.get("order", []) if isinstance(servers.get("order"), list) else []:
            if isinstance(item, dict) and isinstance(item.get("server"), str):
                order.append(("server", item["server"]))
            elif isinstance(item, dict) and isinstance(item.get("folder"), list) and len(item["folder"]) == 2 \
                    and all(isinstance(part, str) for part in item["folder"]):
                order.append(("folder", *item["folder"]))
        for entry in servers.get("icons", []) if isinstance(servers.get("icons"), list) else []:
            if not isinstance(entry, dict):
                continue
            icon = _icon([entry.get("icon"), entry.get("color", "")])
            if icon and isinstance(entry.get("server"), str):
                icons[("server", entry["server"])] = icon
            elif icon and isinstance(entry.get("folder"), list) and len(entry["folder"]) == 2 \
                    and all(isinstance(part, str) for part in entry["folder"]):
                icons[("folder", *entry["folder"])] = icon
    books = []
    for item in data.get("books", []) if data.get("books") is not None else []:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
            raise ValueError(tr("Filen innehåller en arbetsbok utan namn."))
        try:
            parse_checks(item.get("cells"))
        except (TypeError, AttributeError, ValueError) as error:
            raise ValueError(tr("Arbetsboken {0} i filen är skadad: {1}", item['name'], error)) from error
        assignments = []
        for entry in item.get("assignments", []) if isinstance(item.get("assignments"), list) else []:
            cell = entry.get("cell") if isinstance(entry, dict) else 0
            targets = load_targets(entry.get("targets")) if isinstance(entry, dict) else ()
            if targets and (cell is None or (type(cell) is int and cell >= 1)):
                assignments.append((cell, str(entry.get("fingerprint", "")), targets))
        expectations = []
        for entry in item.get("expectations", []) if isinstance(item.get("expectations"), list) else []:
            cell = entry.get("cell") if isinstance(entry, dict) else 0
            if type(cell) is int and cell >= 1:
                fail, require = _patterns(entry.get("fail_if")), _patterns(entry.get("require"))
                if fail or require:
                    expectations.append((cell, str(entry.get("fingerprint", "")), fail, require))
        books.append({
            "name": " ".join(item["name"].split()),
            "cells": item["cells"],
            "in_suite": item.get("in_suite") is True,
            "category": item["category"].strip()[:40] if isinstance(item.get("category"), str) else "",
            "icon": _icon(item.get("icon")),
            "assignments": tuple(assignments),
            "expectations": tuple(expectations),
        })
    actions = []
    for record in data.get("quick_actions", []) if data.get("quick_actions") is not None else []:
        if not isinstance(record, dict):
            raise ValueError(tr("Filen innehåller en ogiltig snabbåtgärd."))
        title, source, fields = (record.get(key, "") for key in ("title", "source", "parameters"))
        if not all(isinstance(value, str) for value in (title, source, fields)) or not title.strip():
            raise ValueError(tr("En snabbåtgärd i filen har ett ogiltigt namn, skript eller variabelfält."))
        icon = record.get("icon") if item_icons.valid_icon(record.get("icon")) else ""
        action = QuickAction(
            title.strip(), source, parse_parameters(fields), load_targets(record.get("targets")),
            record.get("empty_is_no_match") is True,
            record["category"].strip() if isinstance(record.get("category"), str) else "",
            icon, record.get("color", "") if icon and record.get("color", "") in item_icons.COLORS else "",
        )
        action.check()
        actions.append(action)
    pictures = {}
    raw = data.get("pictures")
    for name, encoded in raw.items() if isinstance(raw, dict) else ():
        if not item_icons.USER_FILE.fullmatch(str(name)) or not isinstance(encoded, str):
            continue
        try:
            content = base64.b64decode(encoded, validate=True)
        except ValueError:
            continue
        if content.startswith(b"\x89PNG\r\n\x1a\n") and len(content) <= PICTURE_LIMIT:
            pictures[name] = content
    return Bundle(
        tuple(hosts), tuple(folders), tuple(order), icons, tuple(books), tuple(actions), pictures,
        data.get("created", "") if isinstance(data.get("created"), str) else "",
    )


def existing(inst, bundle):
    """How many of each part already exist here (same server name, workbook name or action name)."""
    stems = {book.stem.casefold() for book in inst.books}
    titles = {action.title.casefold() for action in inst.quick_actions}
    return {
        "servers": sum(host.id in inst.hosts for host in bundle.hosts),
        "books": sum(book["name"].casefold() in stems for book in bundle.books),
        "quick_actions": sum(action.title.casefold() in titles for action in bundle.quick_actions),
    }


def file_name(name):
    return BAD_NAME.sub("_", name).strip(" .") or tr("Arbetsbok")


def merge(inst, bundle, parts, *, replace_existing, book_dir):
    """The installation after importing ``parts``; book files to write are in the outcome."""
    outcome = Outcome()
    hosts, folders, folder_auth = dict(inst.hosts), set(inst.folders), dict(inst.folder_auth)
    order, icons = list(inst.order), dict(inst.item_icons)
    books, categories = dict(inst.books), dict(inst.book_categories)
    assignments, expectations = list(inst.assignments.items), list(inst.expectations.items)
    actions = list(inst.quick_actions)
    used_pictures = []

    if "servers" in parts:
        for host in bundle.hosts:
            if host.id in hosts and not replace_existing:
                outcome.skipped["servers"].append(host.id)
                continue
            (outcome.replaced if host.id in hosts else outcome.added)["servers"].append(host.id)
            hosts[host.id] = host
            key = ("server", host.id)
            if key in bundle.icons:
                icons[key] = bundle.icons[key]
                used_pictures.append(bundle.icons[key][0])
            elif replace_existing:
                icons.pop(key, None)
        for anchor, path, auth in bundle.folders:
            folder = (anchor, path)
            if anchor and anchor not in hosts:
                continue
            new = folder not in folders
            folders.add(folder)
            if auth is not None and (new or replace_existing):
                folder_auth[folder] = auth
            key = ("folder", anchor, path)
            if key in bundle.icons and (new or replace_existing):
                icons[key] = bundle.icons[key]
                used_pictures.append(bundle.icons[key][0])
        for key in bundle.order:
            exists = key[1] in hosts if key[0] == "server" else (key[1], key[2]) in folders
            if exists and key not in order:
                order.append(key)

    if "books" in parts:
        by_stem = {book.stem.casefold(): book for book in books}
        names = {path.name.casefold() for path in book_dir.glob("*.sshbook")} if book_dir.is_dir() else set()
        names |= {book.name.casefold() for book in books if book.parent == book_dir}
        for item in bundle.books:
            current = by_stem.get(item["name"].casefold())
            if current is not None and not replace_existing:
                outcome.skipped["books"].append(item["name"])
                continue
            if current is not None:
                path = current
                outcome.replaced["books"].append(item["name"])
            else:
                stem, number = file_name(item["name"]), 1
                while (candidate := f"{stem}.sshbook" if number == 1 else f"{stem} ({number}).sshbook").casefold() \
                        in names:
                    number += 1
                names.add(candidate.casefold())
                path = book_dir / candidate
                outcome.added["books"].append(item["name"])
            key = str(path)
            outcome.book_files[path] = item["cells"]
            books[path] = item["in_suite"]
            assignments = [entry for entry in assignments if entry.book != key] + [
                Assignment(key, cell, fingerprint, targets) for cell, fingerprint, targets in item["assignments"]
            ]
            expectations = [entry for entry in expectations if entry.book != key] + [
                Rule(key, cell, fingerprint, fail, require) for cell, fingerprint, fail, require in item["expectations"]
            ]
            if item["category"]:
                categories[key] = item["category"]
            else:
                categories.pop(key, None)
            if item["icon"]:
                icons[("book", key)] = item["icon"]
                used_pictures.append(item["icon"][0])
            else:
                icons.pop(("book", key), None)

    if "quick_actions" in parts:
        targets_known = known_folders(hosts, folders)
        for action in bundle.quick_actions:
            # Server assignments only count where the same server or folder exists here.
            action = replace(action, targets=tuple(
                target for target in action.targets
                if (target[0] == "server" and target[1] in hosts)
                or (target[0] == "folder" and (target[1], target[2]) in targets_known)
            ))
            index = next((i for i, other in enumerate(actions) if other.title.casefold() == action.title.casefold()),
                         None)
            if index is not None and not replace_existing:
                outcome.skipped["quick_actions"].append(action.title)
                continue
            if index is None:
                actions.append(action)
                outcome.added["quick_actions"].append(action.title)
            else:
                actions[index] = action
                outcome.replaced["quick_actions"].append(action.title)
            if action.icon:
                used_pictures.append(action.icon)

    outcome.pictures = {name: bundle.pictures[name] for name in used_pictures if name in bundle.pictures}
    # Icons whose picture is neither here nor in the file fall back to the standard icon.
    missing = {name for name in used_pictures if name.startswith("file:") and name not in outcome.pictures
               and not (item_icons.user_icon_dir() / name[5:]).is_file()}
    if missing:
        icons = {key: value for key, value in icons.items() if value[0] not in missing}
        actions = [replace(action, icon="", color="") if action.icon in missing else action for action in actions]
    result = Installation(
        hosts, books, folders, {key: value for key, value in folder_auth.items() if key in folders},
        Assignments(assignments), order, Rules(expectations), categories, icons, actions,
    )
    return result, outcome


def write_files(outcome):
    """Write imported workbooks and pictures; returns the paths written."""
    written = []
    for path, cells in outcome.book_files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cells, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    folder = item_icons.user_icon_dir()
    for name, content in outcome.pictures.items():
        target = folder / name[5:]
        if not target.is_file():
            folder.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            written.append(target)
    return written
