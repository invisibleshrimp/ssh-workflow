"""Output rules for cells: a cell run is a deviation ("Avvikelse") when its output contains a
forbidden pattern or lacks a required one, even if the script itself ended with exit code 0.

Rules are stored in the app's settings.json next to the server assignments and follow cells
the same way (cell number plus a fingerprint of the script), so .sshbook files are unchanged.
Patterns are plain text, or /regex/flags like the #@ host rules.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from i18n import tr
from assignments import fingerprint
from ssh_core import read_json


@dataclass(frozen=True)
class Rule:
    book: str
    cell: int
    fingerprint: str
    fail: tuple
    require: tuple


def compile_pattern(pattern):
    """Return a matcher for one pattern; raises ValueError for an invalid regular expression."""
    match = re.fullmatch(r"/(.+)/([ims]*)", pattern)
    if not match:
        return lambda text: pattern in text
    expression, flags = match.groups()
    options = sum(flag for name, flag in (("i", re.I), ("m", re.M), ("s", re.S)) if name in flags)
    try:
        compiled = re.compile(expression, options | re.M)
    except re.error as error:
        raise ValueError(tr("Ogiltigt reguljärt uttryck {0}: {1}", pattern, error)) from None
    return lambda text: compiled.search(text) is not None


def evaluate(output, fail, require):
    """Problems found in ``output``: forbidden patterns present and required patterns missing."""
    problems = []
    for pattern in fail:
        if compile_pattern(pattern)(output):
            problems.append(tr("utskriften innehåller {0}", pattern))
    for pattern in require:
        if not compile_pattern(pattern)(output):
            problems.append(tr("utskriften saknar {0}", pattern))
    return problems


def _patterns(value):
    return tuple(item for item in value if isinstance(item, str) and item.strip()) if isinstance(value, list) else ()


def load_rules(path):
    try:
        data = read_json(path).get("expectations", []) if path.is_file() else []
    except (OSError, ValueError, AttributeError):
        return Rules()
    items = []
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("book"), str):
            continue
        cell = entry.get("cell")
        if type(cell) is not int or cell < 1:
            continue
        fail, require = _patterns(entry.get("fail_if")), _patterns(entry.get("require"))
        if fail or require:
            items.append(Rule(entry["book"], cell, str(entry.get("fingerprint", "")), fail, require))
    return Rules(items)


class Rules:
    def __init__(self, items=()):
        self.items = tuple(items)

    def dump(self):
        return [
            {"book": item.book, "cell": item.cell, "fingerprint": item.fingerprint,
             "fail_if": list(item.fail), "require": list(item.require)}
            for item in self.items
        ]

    def for_cells(self, book, checks):
        """Map cell number -> (fail, require, changed); ``changed`` means the script was edited elsewhere."""
        key = str(book)
        entries = [item for item in self.items if item.book == key]
        prints = {check.number: fingerprint(check) for check in checks}
        result, remaining, moved = {}, [], []
        for item in entries:
            if prints.get(item.cell) == item.fingerprint and item.cell not in result:
                result[item.cell] = (item.fail, item.require, False)
            else:
                remaining.append(item)
        for item in remaining:
            match = next((n for n, value in prints.items() if value == item.fingerprint and n not in result), None)
            if match is not None:
                result[match] = (item.fail, item.require, False)
            else:
                moved.append(item)
        for item in moved:
            if item.cell in prints and item.cell not in result:
                result[item.cell] = (item.fail, item.require, True)
        return result

    def with_cell(self, book, check, checks, fail, require):
        key = str(book)
        kept = []
        for item in self.items:
            if item.book == key and check.number in Rules([item]).for_cells(book, checks):
                continue
            kept.append(item)
        if fail or require:
            kept.append(Rule(key, check.number, fingerprint(check), tuple(fail), tuple(require)))
        return Rules(kept)

    def renumbered(self, book, checks, number_map):
        key = str(book)
        by_number = {check.number: check for check in checks}
        items = []
        for item in self.items:
            if item.book != key:
                items.append(item)
                continue
            number = number_map.get(item.cell)
            if number in by_number:
                items.append(replace(item, cell=number, fingerprint=fingerprint(by_number[number])))
        return Rules(items)

    def pruned(self, books):
        names = {str(book) for book in books}
        return Rules(item for item in self.items if item.book in names)
