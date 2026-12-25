"""Find the names the user lists (people, businesses) in a text, ignoring case and accents."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from roost.privacy.detect import Found

NameKind = Literal["person", "business", "address"]

_TAIL = r"(?:['’]s|s)?"


@dataclass(frozen=True)
class ListedName:
    """One listed name: its canonical text and the other ways it is written."""

    id: str
    kind: NameKind
    name: str
    variants: tuple[str, ...]
    note: str = ""


def _fold_char(char: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
    return plain.casefold()


def fold(text: str) -> str:
    """Lower-case ``text`` and strip its accents."""
    return "".join(_fold_char(char) for char in text)


def _folded_with_map(text: str) -> tuple[str, tuple[int, ...]]:
    """The folded text and, for each folded character, the index of the original one it came from."""
    chars: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        for folded in _fold_char(char):
            chars.append(folded)
            origin.append(index)
    return "".join(chars), tuple(origin)


def _term_pattern(term: str) -> str:
    return r"\s+".join(re.escape(word) for word in term.split())


def _terms(names: tuple[ListedName, ...]) -> dict[str, ListedName]:
    table: dict[str, ListedName] = {}
    for entry in names:
        for raw in (entry.name, *entry.variants):
            key = " ".join(fold(raw).split())
            if key:
                table.setdefault(key, entry)
    return table


def find_listed(text: str, names: tuple[ListedName, ...]) -> tuple[Found, ...]:
    """Every listed name in ``text``, in order and never overlapping, the longest match first."""
    table = _terms(names)
    if not table or not text:
        return ()
    ordered = sorted(table, key=len, reverse=True)
    pattern = re.compile(r"(?<!\w)(" + "|".join(_term_pattern(term) for term in ordered) + r")" + _TAIL + r"(?!\w)")
    folded, origin = _folded_with_map(text)
    found: list[Found] = []
    for match in pattern.finditer(folded):
        entry = table[" ".join(match.group(1).split())]
        start, end = origin[match.start(1)], origin[match.end(1) - 1] + 1
        found.append(Found(entry.kind, start, end, entry.name))
    return tuple(found)
