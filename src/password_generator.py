"""Preferences and cryptographically random passwords for quick-action inputs."""
import secrets
import string
from dataclasses import dataclass, fields

from i18n import tr


MIN_LENGTH, MAX_LENGTH = 8, 128
SIMILAR = "iIl1oO0"
CHARACTER_GROUPS = (
    ("uppercase", "Stora bokstäver", string.ascii_uppercase),
    ("lowercase", "Små bokstäver", string.ascii_lowercase),
    ("digits", "Siffror", string.digits),
    ("symbols", "Symboler", "!@#$%^&*()+"),
    ("other_symbols", "Andra symboler", "~\x60[];?,"),
)


@dataclass(frozen=True)
class PasswordOptions:
    length: int = 20
    uppercase: bool = True
    lowercase: bool = True
    digits: bool = True
    symbols: bool = False
    other_symbols: bool = False
    no_duplicates: bool = True
    exclude_similar: bool = True
    require_each: bool = True

    @classmethod
    def from_data(cls, data):
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        options = cls(**{
            field.name: data[field.name] for field in fields(cls)
            if field.name in data and type(data[field.name]) is type(getattr(defaults, field.name))
        })
        try:
            options.character_groups()
        except ValueError:
            return defaults
        return options

    def character_groups(self):
        if not MIN_LENGTH <= self.length <= MAX_LENGTH:
            raise ValueError(tr("Välj en lösenordslängd mellan {0} och {1}.", MIN_LENGTH, MAX_LENGTH))
        excluded = SIMILAR if self.exclude_similar else ""
        groups = tuple(
            "".join(char for char in chars if char not in excluded)
            for name, _, chars in CHARACTER_GROUPS if getattr(self, name)
        )
        if not groups:
            raise ValueError(tr("Välj minst en teckentyp."))
        available = sum(map(len, groups))
        if self.no_duplicates and self.length > available:
            raise ValueError(tr("Högst {0} tecken är möjliga utan dubbletter med de här valen.", available))
        return groups

    def generate(self):
        groups = self.character_groups()
        alphabet = "".join(groups)
        random = secrets.SystemRandom()
        while True:
            chars = (random.sample(alphabet, self.length) if self.no_duplicates
                     else [random.choice(alphabet) for _ in range(self.length)])
            used = set(chars)
            if not self.require_each or all(not used.isdisjoint(group) for group in groups):
                return "".join(chars)
