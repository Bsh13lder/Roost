"""Find contact details and account numbers in a text: emails, phone numbers, IBANs, card numbers and Spanish
DNI/NIE numbers. Pure functions; numbers with a check (IBAN, card, DNI/NIE) count only when the check holds.

A match that fails its check is tried again cut at its separators (review round 1, 2026-11-14), so an IBAN with
"BIC: …" after it or a card with its security code after it is still found."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from roost.privacy.constants import (
    CARD_DIGITS_MAX,
    CARD_DIGITS_MIN,
    DNI_LETTERS,
    FILE_EXTENSIONS,
    IBAN_CHARS_MAX,
    IBAN_CHARS_MIN,
    IBAN_MODULUS,
    INTL_PHONE_DIGITS_MIN,
    NIE_PREFIXES,
    PHONE_CUES,
    PHONE_DIGITS_MAX,
    PHONE_DIGITS_MIN,
    PRIVATE_KINDS,
    UK_PHONE_DIGITS,
)

_EMAIL = re.compile(r"(?<![\w.+%-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.([A-Za-z]{2,})")
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}\d{2}(?:[ \-]?[A-Za-z0-9]{4}){2,7}(?:[ \-]?[A-Za-z0-9]{1,4})?"
                   r"(?![A-Za-z0-9])")
_CARD = re.compile(r"(?<![\d/=#?&])(?:\d[ -]?){12,18}\d(?![\d])")
_ID = re.compile(r"(?<![\w])(?:[XYZ]\d{7}|\d{8})[A-Z](?![\w])")
_INTL_PHONE = re.compile(r"(?<![\w+])\+\d{1,3}(?:[ .\-]?\(?\d{1,4}\)?){2,6}(?![\d])")
_PHONE = re.compile(r"(?<![\w+(#])(?<!\d[ \-])(?:\(\d{2,4}\)[ \-]?|\d{2,4}[ \-])(?:\d{2,4}[ \-]){1,3}\d{2,4}"
                    r"(?![\w])(?![ \-]?\d)(?!\s?[€$£%])")
_DOTTED_PHONE = re.compile(r"(?<![\w.#])\d{3}\.\d{3}\.\d{3,4}(?![.\w])")
_UK_PHONE = re.compile(r"(?<![\w#])0\d{4} ?\d{3} ?\d{3}(?![\w])")
_CUED_PHONE = re.compile(r"(?<![\w])(?:" + "|".join(PHONE_CUES) + r")\b[\s.:]{0,3}(\+?\d{9,15})(?![\w])", re.I)
_SEPARATORS = " -."


@dataclass(frozen=True)
class Found:
    """One private value: its kind (``PRIVATE_KINDS``), where it sits and the text itself."""

    kind: str
    start: int
    end: int
    value: str


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _luhn(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 1:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def _iban_ok(text: str) -> bool:
    compact = re.sub(r"[ \-]", "", text).upper()
    if not (IBAN_CHARS_MIN <= len(compact) <= IBAN_CHARS_MAX and compact[2:4].isdigit()):
        return False
    moved = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in moved)) % IBAN_MODULUS == 1


def _card_ok(text: str) -> bool:
    digits = _digits(text)
    return CARD_DIGITS_MIN <= len(digits) <= CARD_DIGITS_MAX and _luhn(digits)


def _id_ok(text: str) -> bool:
    head = text[:-1]
    if head[0] in NIE_PREFIXES:
        head = str(NIE_PREFIXES.index(head[0])) + head[1:]
    return DNI_LETTERS[int(head) % len(DNI_LETTERS)] == text[-1]


def _phone_ok(text: str) -> bool:
    count = len(_digits(text))
    least = INTL_PHONE_DIGITS_MIN if text.startswith("+") else PHONE_DIGITS_MIN
    return least <= count <= PHONE_DIGITS_MAX


def _national_ok(text: str) -> bool:
    """A grouped number without "+": not when every group has four digits ("1234 5678 9012", a reference) or
    when four or more groups all have three ("100-200-300-400")."""
    sizes = [len(group) for group in re.findall(r"\d+", text)]
    reference = set(sizes) == {4} or (len(sizes) >= 4 and set(sizes) == {3})
    return _phone_ok(text) and not reference


def _email_ok(match: re.Match[str]) -> bool:
    return match.group(1).lower() not in FILE_EXTENSIONS


Check = Callable[[str], bool]
# kind, pattern, the check on the text, whether a failed match is tried again cut at its separators
_RULES: tuple[tuple[str, re.Pattern[str], Check, bool], ...] = (
    ("iban", _IBAN, _iban_ok, True),
    ("card", _CARD, _card_ok, True),
    ("id", _ID, _id_ok, False),
    ("phone", _INTL_PHONE, _phone_ok, True),
    ("phone", _PHONE, _national_ok, False),
    ("phone", _DOTTED_PHONE, _phone_ok, False),
    ("phone", _UK_PHONE, lambda text: len(_digits(text)) == UK_PHONE_DIGITS, False),
)


def _shortest_fit(value: str, ok: Check) -> str | None:
    """The longest part of ``value`` cut at a separator that passes ``ok``, or None."""
    cuts = [i for i, char in enumerate(value) if char in _SEPARATORS]
    for cut in reversed(cuts):
        part = value[:cut].rstrip(_SEPARATORS)
        if ok(part):
            return part
    return None


def _checked(kind: str, pattern: re.Pattern[str], ok: Check, retry: bool, text: str) -> list[Found]:
    found: list[Found] = []
    for match in pattern.finditer(text):
        value = match.group(0)
        if not ok(value):
            value = _shortest_fit(value, ok) if retry else None
        if value:
            found = [*found, Found(kind, match.start(), match.start() + len(value), value)]
    return found


def _candidates(text: str) -> list[Found]:
    found = [Found("email", m.start(), m.end(), m.group(0)) for m in _EMAIL.finditer(text) if _email_ok(m)]
    found += [Found("phone", m.start(1), m.end(1), m.group(1)) for m in _CUED_PHONE.finditer(text)]
    for kind, pattern, ok, retry in _RULES:
        found += _checked(kind, pattern, ok, retry, text)
    return found


Finder = Callable[[str], tuple[Found, ...]]


_TRIM = " \t\n,;:"


def _piece(text: str, start: int, end: int, kind: str) -> Found | None:
    """``text[start:end]`` with separators trimmed off both ends, as a find of ``kind``; None when nothing is left."""
    raw = text[start:end]
    lead = len(raw) - len(raw.lstrip(_TRIM))
    kept = raw.strip(_TRIM)
    return Found(kind, start + lead, start + lead + len(kept), kept) if kept else None


def _outside(found: Found, firm: tuple[Found, ...], text: str) -> tuple[Found, ...]:
    """``found`` as it may stand beside the firm spans: whole when it overlaps none or holds each it overlaps whole,
    else cut into the pieces outside the firm spans it only partly overlaps."""
    partial = [f for f in firm if f.start < found.end and found.start < f.end
               and not (found.start <= f.start and f.end <= found.end)]
    if not partial:
        return (found,)
    pieces: list[Found] = []
    cursor = found.start
    for span in partial:
        piece = _piece(text, cursor, max(cursor, span.start), found.kind)
        pieces = [*pieces, piece] if piece is not None else pieces
        cursor = max(cursor, span.end)
    last = _piece(text, cursor, found.end, found.kind) if cursor < found.end else None
    return tuple([*pieces, last] if last is not None else pieces)


def _no_overlap(ranked: list[Found]) -> tuple[Found, ...]:
    kept: list[Found] = []
    for found in ranked:
        if not kept or found.start >= kept[-1].end:
            kept = [*kept, found]
    return tuple(kept)


def _rank(found: Found) -> tuple[int, int, int]:
    return (found.start, PRIVATE_KINDS.index(found.kind), found.start - found.end)


def find_private(text: str, extra: tuple[Finder, ...] = (), strong: tuple[Finder, ...] = ()) -> tuple[Found, ...]:
    """Every private value in ``text``, in order and never overlapping: the earliest wins, then the kind first in
    ``PRIVATE_KINDS``, then the longest. ``extra`` finders (addresses, a model's finds) add to the built-in kinds.
    ``strong`` finders (listed names) win every overlap: another find that only partly covers one is cut to its
    pieces outside it, so no part of a listed name is ever left beside a placeholder; a find that holds a listed
    name whole (an email with the name in it) still hides it whole."""
    firm = _no_overlap(sorted((item for finder in strong for item in finder(text)), key=_rank))
    candidates = [*_candidates(text), *(item for finder in extra for item in finder(text))]
    cut = [piece for found in candidates for piece in _outside(found, firm, text)]
    return _no_overlap(sorted([*firm, *cut], key=_rank))
