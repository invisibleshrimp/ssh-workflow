from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from i18n import tr
from assignments import dump_targets, load_targets
from ssh_core import parse_checks, read_json


PARAMETER = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
DATE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?: [0-9]{2}:[0-9]{2}:[0-9]{2})?")


FIELD_TYPES = ("", "text", "password", "date", "datetime", "dropdown", "checkbox", "number", "multi", "textarea", "email")


@dataclass(frozen=True)
class QuickParameter:
    name: str
    label: str
    kind: str = ""
    choices: tuple[str, ...] = ()
    required: bool = True

    @property
    def is_datetime(self):
        return self.kind == "datetime"

    @property
    def calendar_kind(self):
        """Offer a picker on automatic fields without changing their saved type or validation."""
        if self.kind:
            return self.kind if self.kind in ("date", "datetime") else ""
        if self.is_password:
            return ""
        words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", f"{self.name} {self.label}").casefold()
        parts = re.findall(r"[^\W_]+", words)
        if "datetime" in parts or re.search(r"\b(?:datum och tid|date (?:and )?time)\b", " ".join(parts)):
            return "datetime"
        if "date" in parts or any(part.endswith("datum") for part in parts):
            return "date"
        return ""

    @property
    def is_password(self):
        if self.kind:
            return self.kind == "password"
        # Split field names such as newPassword, new_password and "Nytt lösenord".
        description = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", f"{self.name} {self.label}").casefold()
        words = re.findall(r"[^\W_]+", description)
        return self.name.casefold() in {"pw", "pwd", "pass"} or any(
            re.fullmatch(r"(?:password|passwd|passphrase|l[öo]senord(?:et)?|l[öo]senfras(?:en)?)\d*", word)
            for word in words
        )

    def normalize(self, value):
        if not value.strip() and not self.required:
            return ""
        if not value.strip() or "\x00" in value:
            raise ValueError(tr("Fyll i {0}.", self.label))
        if self.kind in ("dropdown", "multi", "checkbox", "number", "email", "date"):
            value = value.strip()
            valid = True
            if self.kind == "dropdown":
                valid = value in self.choices
            elif self.kind == "multi":
                valid = all(item in self.choices for item in value.split(","))
            elif self.kind == "checkbox":
                valid = value in ("0", "1")
            elif self.kind == "number":
                valid = re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value)
            elif self.kind == "email":
                valid = re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", value)
            else:
                try:
                    valid = datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d") == value
                except ValueError:
                    valid = False
            if not valid:
                raise ValueError(tr("Ogiltigt värde för {0}.", self.label))
        if not self.is_datetime:
            return value

        value = value.strip()
        try:
            if DATE_TIME.fullmatch(value):
                if len(value) == 10:
                    value += " 00:00:00"
                if datetime.fromisoformat(value).isoformat(sep=" ", timespec="seconds") == value:
                    return value
        except ValueError:
            pass
        raise ValueError(tr("Ange ett giltigt datum för {0} (ÅÅÅÅ-MM-DD eller ÅÅÅÅ-MM-DD HH:MM:SS).", self.label))


def parse_parameters(text):
    fields = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        field, _, label = line.partition("=")
        field = field.strip()
        required = not field.endswith("?")
        name, separator, kind = field.removesuffix("?").partition(":")
        name, kind, label = name.strip(), kind.strip(), label.strip()
        if not PARAMETER.fullmatch(name) or name in fields:
            raise ValueError(tr("Ogiltigt eller dubblerat variabelnamn: {0}", name))
        kind, options, raw = kind.partition("(")
        choices = tuple(v.strip() for v in raw[:-1].split(",")) if options else ()
        if separator and (not kind or kind not in FIELD_TYPES):
            raise ValueError(tr("Okänd fälttyp för {0}.", name))
        if kind in ("dropdown", "multi"):
            if (not raw.endswith(")") or not all(choices) or len(set(choices)) != len(choices)
                    or any("(" in v or ")" in v for v in choices)):
                raise ValueError(tr("Ange unika alternativ för {0}.", name))
        elif options:
            raise ValueError(tr("Okänd fälttyp för {0}.", name))
        fields[name] = QuickParameter(name, label or name, kind, choices, required)
    return tuple(fields.values())


@dataclass(frozen=True)
class QuickAction:
    title: str
    source: str
    parameters: tuple[QuickParameter, ...] = ()
    targets: tuple = ()
    empty_is_no_match: bool = False
    category: str = ""
    icon: str = ""
    color: str = ""
    risk: str = ""

    def check(self):
        checks = parse_checks([{"kind": 2, "language": "shellscript", "value": self.source}])
        if not checks:
            raise ValueError(tr("Skriv ett kommando eller skript för åtgärden."))
        check = checks[0]
        if check.unsupported:
            raise ValueError(check.unsupported)
        try:
            check.matches("")
        except re.error as error:
            raise ValueError(tr("Värdregeln har ett ogiltigt reguljärt uttryck: {0}", error)) from error
        return check

    def bind_values(self, check, values):
        if not self.parameters:
            return check
        assignments = [
            f"export {parameter.name}={shlex.quote(values[parameter.name])}" for parameter in self.parameters
        ]
        # Set shell variables inside the remote shell, then run the parsed command
        # with its usual interpreter. Values stay data even when they contain quotes.
        command = "\n".join((*assignments, check.command()))
        return replace(check, source=command, interpreter="sh -c")


def load_actions(path):
    """Quick actions from a JSON file (the app's own list or an exported template)."""
    if not path.is_file():
        return []
    records = read_json(path)
    if not isinstance(records, list):
        raise ValueError(tr("Filen med snabbåtgärder måste innehålla en lista."))
    actions = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(tr("Filen innehåller en ogiltig snabbåtgärd."))
        title, source, fields = (record.get(key, "") for key in ("title", "source", "parameters"))
        if not all(isinstance(value, str) for value in (title, source, fields)) or not title.strip():
            raise ValueError(tr("En snabbåtgärd har ett ogiltigt namn, skript eller variabelfält."))
        actions.append(QuickAction(
            title, source, parse_parameters(fields), load_targets(record.get("targets")),
            record.get("empty_is_no_match") is True,
            record["category"].strip() if isinstance(record.get("category"), str) else "",
            record["icon"] if isinstance(record.get("icon"), str) else "",
            record["color"] if isinstance(record.get("color"), str) else "",
            record.get("risk") if record.get("risk") in ("read", "change", "destroy") else "",
        ))
    return actions


def format_parameters(parameters):
    lines = []
    for parameter in parameters:
        field = f"{parameter.name}:{parameter.kind}" if parameter.kind else parameter.name
        if parameter.choices:
            field += "(" + ",".join(parameter.choices) + ")"
        if not parameter.required:
            field += "?"
        lines.append(f"{field} = {parameter.label}")
    return "\n".join(lines)


def save_actions(path, actions):
    records = [
        {
            "title": action.title, "source": action.source, "parameters": format_parameters(action.parameters),
            "targets": dump_targets(action.targets), "empty_is_no_match": action.empty_is_no_match,
            "category": action.category, "icon": action.icon, "color": action.color, "risk": action.risk,
        }
        for action in actions
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        staged = Path(file.name)
    try:
        staged.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)
