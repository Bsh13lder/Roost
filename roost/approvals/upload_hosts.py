"""What your Yes on an ``upload_picture`` or ``upload_file`` card covers (owner, 2026-12-06: "one OK for the set").

A card's Yes runs outside any run; the run that carries on is the card's ``card_answer`` item. That run reads the
cards its own items answer: a Yes on a picture card (it uploaded, or the box said no) lets the run's later uploads of
your chat's photos to that same site go in with no new card. A Yes on a file card (2026-12-19, final review) covers
only that same file on that same site: another file, or another site, asks again, and a photo OK never covers a
file nor a file OK a photo. Only the site (and the file's id) is carried: the fence, the page's site, the file and the
box are checked again on every upload."""

from __future__ import annotations

from typing import Any, Iterable, Protocol

from roost.approvals.models import CardState
from roost.work.models import WorkKind

UPLOAD_TOOL = "upload_picture"
FILE_UPLOAD_TOOL = "upload_file"
UPLOAD_TOOLS: frozenset[str] = frozenset({UPLOAD_TOOL, FILE_UPLOAD_TOOL})
_SAID_YES = frozenset({CardState.APPROVED, CardState.FAILED})   # FAILED: your Yes ran and the page refused it
_SITE = "site"
_FILE_ID = "file_id"


class AnsweredCards(Protocol):
    async def card_for_answer(self, user_id: str, item_id: str) -> Any: ...


def _said_yes_step(card: Any, tool: str) -> Any:
    """The card's step when you said Yes to a card of ``tool``, else ``None``."""
    if card is None or card.state not in _SAID_YES or not card.steps or card.steps[0].tool != tool:
        return None
    return card.steps[0]


def _text(step: Any, key: str) -> str:
    value = step.arguments.get(key) if step is not None else None
    return value if isinstance(value, str) else ""


async def _answered(cards: AnsweredCards | None, user_id: str, items: Iterable[Any]) -> list[Any]:
    if cards is None:
        return []
    return [await cards.card_for_answer(user_id, item.id) for item in items if item.kind is WorkKind.CARD_ANSWER]


async def approved_upload_hosts(cards: AnsweredCards | None, user_id: str, items: Iterable[Any]) -> frozenset[str]:
    """The sites of the picture cards you said Yes to whose answers are among this run's ``card_answer`` items."""
    sites = [_text(_said_yes_step(card, UPLOAD_TOOL), _SITE) for card in await _answered(cards, user_id, items)]
    return frozenset(site for site in sites if site)


async def approved_file_uploads(cards: AnsweredCards | None, user_id: str,
                                items: Iterable[Any]) -> frozenset[tuple[str, str]]:
    """(site, file id) of the file cards you said Yes to whose answers are among this run's items."""
    steps = [_said_yes_step(card, FILE_UPLOAD_TOOL) for card in await _answered(cards, user_id, items)]
    pairs = [(_text(s, _SITE), _text(s, _FILE_ID)) for s in steps if s is not None]
    return frozenset((site, file_id) for site, file_id in pairs if site and file_id)
