"""Server assignments for workbooks and cells, stored in the app's settings.json.

A workbook or a single cell can be assigned servers and folders. When a run starts, a
cell's own assignment wins, then its workbook's, and otherwise the servers selected in
the sidebar are used. Host rules (#@) in the cell still filter the result.

Cells are identified by their number plus a fingerprint of their script, so an
assignment follows a cell that moves and is flagged when the cell changes outside the app.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace

from host_tree import folder_iid
from ssh_core import read_json


def fingerprint(check):
    return hashlib.sha1(check.source.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Assignment:
    book: str
    cell: int | None
    fingerprint: str
    targets: tuple


def _target(item):
    if isinstance(item, dict) and isinstance(item.get("server"), str) and item["server"]:
        return ("server", item["server"])
    folder = item.get("folder") if isinstance(item, dict) else None
    if isinstance(folder, list) and len(folder) == 2 and all(isinstance(part, str) for part in folder) and folder[1]:
        return ("folder", folder[0], folder[1])
    return None


def load_targets(items):
    return tuple(target for target in map(_target, items) if target) if isinstance(items, list) else ()


def dump_targets(targets):
    return [
        {"server": target[1]} if target[0] == "server" else {"folder": [target[1], target[2]]}
        for target in targets
    ]


def load_assignments(path):
    """Read assignments; malformed entries are skipped so they never block the app."""
    try:
        data = read_json(path).get("assignments", []) if path.is_file() else []
    except (OSError, ValueError, AttributeError):
        return Assignments()
    items = []
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("book"), str):
            continue
        cell = entry.get("cell")
        if cell is not None and (type(cell) is not int or cell < 1):
            continue
        targets = load_targets(entry.get("targets"))
        if targets:
            items.append(Assignment(entry["book"], cell, str(entry.get("fingerprint", "")), targets))
    return Assignments(items)


class Assignments:
    def __init__(self, items=()):
        self.items = tuple(items)

    def dump(self):
        records = []
        for item in self.items:
            record = {"book": item.book, "cell": item.cell}
            if item.cell is not None:
                record["fingerprint"] = item.fingerprint
            record["targets"] = dump_targets(item.targets)
            records.append(record)
        return records

    def book_targets(self, book):
        key = str(book)
        return next((item.targets for item in self.items if item.book == key and item.cell is None), ())

    def cell_targets(self, book, checks):
        """Map cell number -> (targets, changed). ``changed`` means the script differs from when it was assigned."""
        key = str(book)
        entries = [item for item in self.items if item.book == key and item.cell is not None]
        prints = {check.number: fingerprint(check) for check in checks}
        result = {}
        remaining = []
        for item in entries:
            if prints.get(item.cell) == item.fingerprint and item.cell not in result:
                result[item.cell] = (item.targets, False)
            else:
                remaining.append(item)
        moved = []
        for item in remaining:
            match = next((number for number, value in prints.items()
                          if value == item.fingerprint and number not in result), None)
            if match is not None:
                result[match] = (item.targets, False)
            else:
                moved.append(item)
        for item in moved:
            if item.cell in prints and item.cell not in result:
                result[item.cell] = (item.targets, True)
        return result

    def with_book(self, book, targets):
        key = str(book)
        items = [item for item in self.items if not (item.book == key and item.cell is None)]
        if targets:
            items.append(Assignment(key, None, "", tuple(targets)))
        return Assignments(items)

    def with_cell(self, book, check, checks, targets):
        key = str(book)
        current = self.cell_targets(book, checks)
        # Drop whichever stored entry currently resolves to this cell, then store it afresh.
        kept = []
        for item in self.items:
            if item.book == key and item.cell is not None:
                resolved = Assignments([item]).cell_targets(book, checks)
                if check.number in resolved and check.number in current:
                    continue
            kept.append(item)
        if targets:
            kept.append(Assignment(key, check.number, fingerprint(check), tuple(targets)))
        return Assignments(kept)

    def renumbered(self, book, checks, number_map):
        """Follow cells moved or removed in the app's workbook editor; refresh fingerprints."""
        key = str(book)
        by_number = {check.number: check for check in checks}
        items = []
        for item in self.items:
            if item.book != key or item.cell is None:
                items.append(item)
                continue
            number = number_map.get(item.cell)
            if number in by_number:
                items.append(replace(item, cell=number, fingerprint=fingerprint(by_number[number])))
        return Assignments(items)

    def pruned(self, hosts, folders, books):
        """Remove targets whose server or folder no longer exists, and entries for removed workbooks."""
        names = {str(book) for book in books}
        items = []
        for item in self.items:
            if item.book not in names:
                continue
            targets = tuple(
                target for target in item.targets
                if (target[0] == "server" and target[1] in hosts)
                or (target[0] == "folder" and (target[1], target[2]) in folders)
            )
            if targets:
                items.append(replace(item, targets=targets))
        return Assignments(items)

    def folder_moved(self, anchor, old_path, new_path):
        def moved(target):
            if target[0] == "folder" and target[1] == anchor and (
                target[2] == old_path or target[2].startswith(old_path + "/")
            ):
                return ("folder", anchor, new_path + target[2][len(old_path):])
            return target

        return Assignments(replace(item, targets=tuple(map(moved, item.targets))) for item in self.items)


def resolve(targets, hosts, rows):
    """Server ids for a set of targets: folders include every server below them."""
    chosen = []
    seen = set()
    folders = {folder_iid(target[1], target[2]) for target in targets if target[0] == "folder"}
    servers = {target[1] for target in targets if target[0] == "server"}
    for iid in hosts:
        include = iid in servers
        parent = rows[iid].parent if iid in rows else ""
        while not include and parent:
            include = parent in folders
            parent = rows[parent].parent if parent in rows else ""
        if include and iid not in seen:
            seen.add(iid)
            chosen.append(iid)
    return chosen


def describe(targets, rows, limit=3):
    names = []
    for target in targets:
        if target[0] == "server":
            names.append(rows[target[1]].name if target[1] in rows else target[1])
        else:
            names.append(target[2].rsplit("/", 1)[-1] + "/")
    text = ", ".join(names[:limit])
    if len(names) > limit:
        text += f" +{len(names) - limit}"
    return text
