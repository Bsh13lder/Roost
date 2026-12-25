"""Gigs (owner, 2026-11-15): a routine moved the page while one of the bot's own Ask cards about a click waited, so
the card's Allow found a different page and did nothing. Now a routine (or a page watch's check) for that bot waits
while such a card is fresh, and runs once it is answered or grown old."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from roost.approvals.models import PendingCall
from roost.constants import ROUTINE_SCREEN_HOLD_MINUTES
from roost.routines.screen_hold import holds_screen

NOW = datetime(2026, 11, 15, 20, 0, tzinfo=timezone.utc)


class _Card:
    def __init__(self, bot_id: str, tool: str, minutes_ago: int) -> None:
        self.bot_id = bot_id
        self.steps = (PendingCall(tool=tool, arguments={}, topic="browsing", title="Click 'Buy Connects'"),)
        self.created_at = (NOW - timedelta(minutes=minutes_ago)).isoformat()


class _Approvals:
    def __init__(self, *cards: _Card) -> None:
        self._cards = cards

    async def list_open(self, user_id: str):
        return self._cards


async def test_a_fresh_click_card_holds_the_screen_for_that_bot_only():
    approvals = _Approvals(_Card("gigs", "click", 3))
    assert await holds_screen(approvals, "u", "gigs", NOW)
    assert not await holds_screen(approvals, "u", "chief", NOW)


async def test_a_card_that_is_not_about_the_screen_or_grew_old_holds_nothing():
    old = _Card("gigs", "press_key", ROUTINE_SCREEN_HOLD_MINUTES + 1)
    other = _Card("gigs", "add_task", 1)
    assert not await holds_screen(_Approvals(old, other), "u", "gigs", NOW)
