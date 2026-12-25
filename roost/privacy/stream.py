"""Streamed model text with real values: a placeholder can arrive cut across two chunks, so the text after an
unclosed bracket (any look-alike opener too) waits (at most ``PLACEHOLDER_MAX_CHARS``) until it is whole or clearly not a placeholder."""

from __future__ import annotations

import re
from collections.abc import Collection

from roost.privacy.constants import (
    LOOKALIKE_CLOSES,
    LOOKALIKE_OPENS,
    PLACEHOLDER_CLOSE,
    PLACEHOLDER_MAX_CHARS,
    PLACEHOLDER_OPEN,
    PRIVATE_KINDS,
)
from roost.privacy.mask import LOOKALIKE_AT_END, Mask, reveal


def could_be_placeholder(tail: str) -> bool:
    """Whether ``tail`` (from an opening bracket on) may still grow into a placeholder such as "⟦email 12⟧" or a
    look-alike such as "[email 12]"."""
    if not tail or tail[0] not in LOOKALIKE_OPENS:
        return False
    rest = tail[1:]
    return any(f"{kind} ".startswith(rest) or re.fullmatch(rf"{kind} \d+", rest) is not None
               for kind in PRIVATE_KINDS)


def _canonical(code: str) -> bool:
    return code.startswith(PLACEHOLDER_OPEN) and code.endswith(PLACEHOLDER_CLOSE)


class DeltaRevealer:
    """One streamed answer's revealer. The held text is this object's own, never shared."""

    def __init__(self, mask: Mask, given: Collection[str] | None = None) -> None:
        self._mask = mask
        self._given = given
        self._held = ""

    def feed(self, text: str) -> str:
        """What can be shown now of everything fed so far."""
        pending = self._held + text
        cut = max(pending.rfind(mark) for mark in LOOKALIKE_OPENS)
        open_tail = cut >= 0 and not any(mark in pending[cut:] for mark in LOOKALIKE_CLOSES)
        if open_tail and len(pending) - cut <= PLACEHOLDER_MAX_CHARS and could_be_placeholder(pending[cut:]):
            self._held = pending[cut:]
            return reveal(pending[:cut], self._mask, self._given)
        whole = LOOKALIKE_AT_END.search(pending) if cut >= 0 else None
        if whole is not None and not _canonical(whole.group(0)):
            # a whole look-alike at the end waits one character: "(" would make it link text
            self._held = pending[whole.start():]
            return reveal(pending[:whole.start()], self._mask, self._given)
        self._held = ""
        return reveal(pending, self._mask, self._given)

    def flush(self) -> str:
        """The held text, as it is: the answer ended or a tool call came."""
        held, self._held = self._held, ""
        return reveal(held, self._mask, self._given)
