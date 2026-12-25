"""Placeholders for private values: built from everything one model request holds, so the same value is the
same placeholder all through it, and numbered in the order the values are first seen."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Collection, Iterable, cast

from roost.privacy.constants import (
    DEFUSED_CLOSE,
    DEFUSED_NUMBER_MARK,
    DEFUSED_OPEN,
    LOOKALIKE_CLOSES,
    LOOKALIKE_OPENS,
    PLACEHOLDER_CLOSE,
    PLACEHOLDER_OPEN,
    NAME_KINDS,
    PRIVATE_KINDS,
)
from roost.privacy.detect import Finder, Found, find_private
from roost.privacy.names import ListedName, NameKind, find_listed, fold

LOOKALIKE_AT_END = re.compile(
    "[" + re.escape("".join(LOOKALIKE_OPENS)) + "](?:" + "|".join(PRIVATE_KINDS) + r") \d+["
    + re.escape("".join(LOOKALIKE_CLOSES)) + "]$")
_PLACEHOLDER = re.compile(
    "[" + re.escape("".join(LOOKALIKE_OPENS)) + "](" + "|".join(PRIVATE_KINDS) + r") (\d+)["
    + re.escape("".join(LOOKALIKE_CLOSES)) + "]")


@dataclass(frozen=True)
class Mask:
    """``by_key``: a value's comparison key → its placeholder; ``by_placeholder``: placeholder → the value as
    first seen; ``found``: the comparison keys the old guessing name finder found (kept in a chat's map only so the
    one-time seed can suggest them; nothing hides or checks them now); ``own``: the
    street addresses' keys found in the user's own text (only those are private to a web search; one read only on
    a web page is hidden from the model all the same)."""

    by_key: tuple[tuple[str, str], ...] = ()
    by_placeholder: tuple[tuple[str, str], ...] = ()
    found: tuple[str, ...] = ()
    own: tuple[str, ...] = ()

    def value_of(self, key: str) -> str | None:
        """The value first seen for comparison key ``key``, or None."""
        placeholder = dict(self.by_key).get(key)
        return None if placeholder is None else dict(self.by_placeholder).get(placeholder)

    def values_of(self, kinds: frozenset[str]) -> tuple[str, ...]:
        """The values first seen for placeholders of these kinds, in numbering order."""
        return tuple(value for placeholder, value in self.by_placeholder if _kind_of(placeholder) in kinds)

    @property
    def empty(self) -> bool:
        return not self.by_key


def _kind_of(placeholder: str) -> str:
    return placeholder[len(PLACEHOLDER_OPEN):-len(PLACEHOLDER_CLOSE)].rsplit(" ", 1)[0]


def value_key(found: Found) -> str:
    """Contact details and numbers: each spelling is its own value (review round 1), so a placeholder gives back
    exactly the text it hid and a quote of your words still matches them (``owner_words``, the Send card).
    Names and addresses: one value whatever the case or accents, so one person is one placeholder."""
    if found.kind in NAME_KINDS:
        return f"{found.kind}:{fold(found.value)}"
    return f"{found.kind}:{found.value}"


def _counts_of(mask: "Mask") -> dict[str, int]:
    counts: dict[str, int] = {}
    for placeholder, _ in mask.by_placeholder:
        number = int(placeholder[:-len(PLACEHOLDER_CLOSE)].rsplit(" ", 1)[1])
        kind = _kind_of(placeholder)
        counts[kind] = max(counts.get(kind, 0), number)
    return counts


def _break_code(match: re.Match[str]) -> str:
    whole = match.group(0)
    return f"{whole[0]}{match.group(1)} {DEFUSED_NUMBER_MARK}{match.group(2)}{whole[-1]}"


def defuse(text: str) -> str:
    """Outside text as the model may read it: placeholder brackets become plain ones, and every look-alike code
    ("[person 3]", "【person 3】") gets ``DEFUSED_NUMBER_MARK`` before its number, so nothing in it can pose as a
    placeholder or reveal when copied. ``hide`` runs this before it inserts its own placeholders."""
    plain = text.replace(PLACEHOLDER_OPEN, DEFUSED_OPEN).replace(PLACEHOLDER_CLOSE, DEFUSED_CLOSE)
    return _PLACEHOLDER.sub(_break_code, plain) if any(mark in plain for mark in LOOKALIKE_OPENS) else plain


def build_mask(
    texts: Iterable[str],
    *,
    extra: tuple[Finder, ...] = (),
    start: Mask = Mask(),
    find_in: Callable[[int], bool] = lambda index: True,
    model_extra: tuple[Finder, ...] = (),
    strong: tuple[Finder, ...] = (),
) -> Mask:
    """The mask for these texts. ``start``'s entries keep their numbers; new values take the next number of
    their kind. ``extra`` finders (addresses) and ``strong`` ones (listed names, which win every overlap) run on
    every text; ``model_extra`` finders (values a model found) run only on texts ``find_in(index)`` allows."""
    keys = dict(start.by_key)
    values = dict(start.by_placeholder)
    counts = _counts_of(start)
    for index, text in enumerate(texts):
        finders = (*extra, *model_extra) if find_in(index) else extra
        for found in find_private(defuse(text), finders, strong):
            key = value_key(found)
            if key in keys:
                continue
            counts = {**counts, found.kind: counts.get(found.kind, 0) + 1}
            placeholder = f"{PLACEHOLDER_OPEN}{found.kind} {counts[found.kind]}{PLACEHOLDER_CLOSE}"
            keys = {**keys, key: placeholder}
            values = {**values, placeholder: found.value}
    return Mask(tuple(keys.items()), tuple(values.items()))


def merge_masks(start: Mask, fresh: Mask) -> Mask:
    """``start`` plus every value of ``fresh`` it lacks, numbered after ``start``'s of the same kind in ``fresh``'s
    order (a chat's stored map plus what one request found)."""
    keys = dict(start.by_key)
    values = dict(start.by_placeholder)
    counts = _counts_of(start)
    fresh_values = dict(fresh.by_placeholder)
    for key, placeholder in fresh.by_key:
        if key in keys:
            continue
        kind = _kind_of(placeholder)
        counts = {**counts, kind: counts.get(kind, 0) + 1}
        new = f"{PLACEHOLDER_OPEN}{kind} {counts[kind]}{PLACEHOLDER_CLOSE}"
        keys = {**keys, key: new}
        values = {**values, new: fresh_values[placeholder]}
    return Mask(tuple(keys.items()), tuple(values.items()))


def only_keys(mask: Mask, keys: frozenset[str]) -> Mask:
    """The part of ``mask`` whose comparison keys are in ``keys``."""
    kept = tuple((key, placeholder) for key, placeholder in mask.by_key if key in keys)
    placeholders = {placeholder for _, placeholder in kept}
    return Mask(kept, tuple(item for item in mask.by_placeholder if item[0] in placeholders))


def _known_names(mask: Mask) -> Finder:
    """A finder for every name or address the mask already holds, so it is hidden in texts that never found it."""
    entries = tuple(ListedName(placeholder, cast(NameKind, _kind_of(placeholder)), value, ())
                    for placeholder, value in mask.by_placeholder if _kind_of(placeholder) in NAME_KINDS)
    return lambda text: find_listed(text, entries)


def hide(text: str, mask: Mask, extra: tuple[Finder, ...] = (), strong: tuple[Finder, ...] = ()) -> str:
    """``text`` as the model reads it: look-alike brackets defused, every known private value a placeholder,
    including a name or address the mask holds that no finder found in this text. ``strong`` finders (listed
    names) win every overlap, as in ``build_mask``."""
    safe = defuse(text)
    keys = dict(mask.by_key)
    parts: list[str] = []
    last = 0
    for found in find_private(safe, (*extra, _known_names(mask)), strong):
        placeholder = keys.get(value_key(found))
        if placeholder is not None:
            parts = [*parts, safe[last:found.start], placeholder]
            last = found.end
    return "".join([*parts, safe[last:]])


def placeholders_of(mask: Mask) -> frozenset[str]:
    """The placeholders ``mask`` holds (what one request gave the model)."""
    return frozenset(placeholder for placeholder, _ in mask.by_placeholder)


def reveal(text: str, mask: Mask, given: Collection[str] | None = None) -> str:
    """The model's text with real values. A canonical placeholder ("⟦person 3⟧") reveals from all of ``mask``; one
    written with look-alike brackets ("[person 3]") only when its placeholder is in ``given`` (the placeholders this
    request gave the model; ``None``: all of ``mask``), so a code copied from outside text can't pull an older value
    out of a chat's map. An unknown code stays as written, and so does a look-alike right before "(" (link text)."""
    if mask.empty or not any(mark in text for mark in LOOKALIKE_OPENS):
        return text
    values = dict(mask.by_placeholder)
    shown = values.keys() if given is None else given

    def one(match: re.Match[str]) -> str:
        canonical = f"{PLACEHOLDER_OPEN}{match.group(1)} {match.group(2)}{PLACEHOLDER_CLOSE}"
        if match.group(0) == canonical:
            return values.get(canonical, match.group(0))
        if text[match.end():match.end() + 1] == "(" or canonical not in shown:
            return match.group(0)   # link text such as "[person 3](https://…)", or a code not given in this request
        return values.get(canonical, match.group(0))
    return _PLACEHOLDER.sub(one, text)


def reveal_args(value: Any, mask: Mask, given: Collection[str] | None = None) -> Any:
    """A tool call's arguments with real values, built anew (the model's own dict is never changed)."""
    if isinstance(value, str):
        return reveal(value, mask, given)
    if isinstance(value, dict):
        return {key: reveal_args(item, mask, given) for key, item in value.items()}
    if isinstance(value, list):
        return [reveal_args(item, mask, given) for item in value]
    if isinstance(value, tuple):
        return tuple(reveal_args(item, mask, given) for item in value)
    return value
