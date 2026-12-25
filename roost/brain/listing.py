"""Pure rules for the hub's lists: a plain word search over decrypted text and tags, and one page of rows."""

from __future__ import annotations

from typing import Sequence, TypeVar

from roost.memory.models import Memory

T = TypeVar("T")


def search_words(query: str | None) -> tuple[str, ...]:
    """The search box's words, case folded; nothing typed is no words."""
    return tuple((query or "").casefold().split())


def matches(memory: Memory, words: tuple[str, ...]) -> bool:
    """Every word is in the memory's text or one of its tags."""
    haystack = " ".join((memory.text, *memory.tags)).casefold()
    return all(word in haystack for word in words)


def page_of(rows: Sequence[T], *, limit: int, offset: int) -> tuple[tuple[T, ...], int]:
    """``(the rows from offset, at most limit of them; how many rows in all)``."""
    return tuple(rows[offset:offset + limit]), len(rows)
