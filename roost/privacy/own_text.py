"""Which texts of a model request are the user's own (design §2.2): the local name model reads only those, and
never the ``<untrusted_page>`` spans inside them. Listed names and addresses are hidden everywhere regardless."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from roost.llm.types import ChatTurn, ModelRequest
from roost.privacy.constants import UNTRUSTED_PAGE_CLOSE, UNTRUSTED_PAGE_OPEN, WEB_RESULT_TOOLS
from roost.privacy.detect import Finder, Found

if TYPE_CHECKING:
    from roost.privacy.sources import NameDetector

_PAGE = re.compile(re.escape(UNTRUSTED_PAGE_OPEN) + r"\b.*?(?:" + re.escape(UNTRUSTED_PAGE_CLOSE) + r"|\Z)", re.S)


def _own_turn(turn: ChatTurn) -> bool:
    if turn.role == "user":
        return True
    return turn.role == "tool" and turn.tool_name not in WEB_RESULT_TOOLS


def own_text_flags(request: ModelRequest) -> tuple[bool, ...]:
    """One flag per text, the system prompt first and then each turn: whether it is the user's own text. The
    system prompt is; a user turn is; a tool result is unless it came from the web; a bot's turn never is."""
    return (True, *(_own_turn(turn) for turn in request.turns))


def cut_pages(text: str) -> str:
    """``text`` with every ``<untrusted_page …>…</untrusted_page>`` span blanked, same length (offsets hold). An
    unclosed span runs to the end."""
    return _PAGE.sub(lambda match: " " * len(match.group(0)), text)


def own_part_finder(detector: "NameDetector") -> Finder:
    """A finder that runs ``detector`` on a text with its page spans blanked out."""
    def find(text: str) -> tuple[Found, ...]:
        return tuple(detector.find(cut_pages(text)))
    return find
