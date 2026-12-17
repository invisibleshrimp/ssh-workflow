"""UI translations. Settings files and user-provided content keep their original values."""
from __future__ import annotations

import json
from pathlib import Path

_language = "sv"
_english = None


def set_language(language):
    global _language
    _language = language if language in ("sv", "en") else "sv"


def english(message):
    global _english
    if _english is None:
        _english = json.loads(Path(__file__).with_name("en.json").read_text(encoding="utf-8"))
    return _english.get(message, message)


def tr(message, *args):
    if _language == "en":
        message = english(message)
    return message.format(*args) if args else message
