"""A routine leaves the bot's page alone while you answer a card about it (Gigs, owner 2026-11-15).

A chat's Ask card about a click, typing or a key is answered by clicking the same control on the same page. A
routine run or a page watch's check of the same bot that moved the page meanwhile made that Allow do nothing. While
such a card is open and younger than ``ROUTINE_SCREEN_HOLD_MINUTES``, the scheduler leaves that bot's routines due
(nothing is skipped) and fires them once the card is answered or has grown old."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from roost.constants import CU_ACT_TOOLS, ROUTINE_SCREEN_HOLD_MINUTES


def _young(created_at: str, now: datetime) -> bool:
    try:
        made = datetime.fromisoformat(created_at)
    except ValueError:
        return False
    made = made if made.tzinfo is not None else made.replace(tzinfo=timezone.utc)
    return now - made < timedelta(minutes=ROUTINE_SCREEN_HOLD_MINUTES)


async def holds_screen(approvals: Any, user_id: str, bot_id: str, now: datetime) -> bool:
    """True when an open Ask card of this bot about its screen is still fresh."""
    for card in await approvals.list_open(user_id):
        if card.bot_id == bot_id and _young(card.created_at, now) and any(
                step.tool in CU_ACT_TOOLS for step in card.steps):
            return True
    return False
