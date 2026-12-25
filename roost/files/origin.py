"""Where a file a bot put in the chat with send_file came from: the fixed words the cards, the owner-chat reviewer and
the bot's own file list say. ``""`` is every other file (yours, a mail's, one fetched from a link)."""

from __future__ import annotations

from types import MappingProxyType
from typing import Final, Mapping

from roost.files.store import FileMeta

MADE: Final = "made"          # the bot made it, in a run and a workspace that held nothing from outside
OUTSIDE: Final = "outside"    # out of a workspace, or from a Board document, that may hold web content
BOARD: Final = "board"        # your own document on the Board (no bot made it)

ORIGIN_WORDS: Final[Mapping[str, str]] = MappingProxyType({
    MADE: "made by the bot", OUTSIDE: "from the bot, may hold web content", BOARD: "from your Documents"})
_PROMPT_WORDS: Final[Mapping[str, str]] = MappingProxyType({
    MADE: "a file I made", OUTSIDE: "a file I sent, may hold web content", BOARD: "a document from the user's Board"})
_SAVE_WORDS: Final[Mapping[str, str]] = MappingProxyType({
    MADE: "Save a file it made to {where}", OUTSIDE: "Save a file from the bot to {where}",
    BOARD: "Save a document of yours to {where}"})


def origin_words(meta: FileMeta) -> str:
    return ORIGIN_WORDS.get(meta.origin, "")


def prompt_words(meta: FileMeta) -> str:
    return _PROMPT_WORDS.get(meta.origin, "")


def save_title(meta: FileMeta, where: str) -> str:
    """The save card's title for a file send_file put in the chat, "" for any other."""
    words = _SAVE_WORDS.get(meta.origin)
    return words.format(where=where) if words else ""


def shows_name(meta: FileMeta) -> bool:
    """Its name is the bot's own or yours. An ``outside`` file's name may be a stranger's, so no card shows it."""
    return meta.origin in (MADE, BOARD)
