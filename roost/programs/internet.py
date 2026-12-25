"""``WorkspaceInternet``: the one door Internet in the workspace (A4) is switched through: the owner's
``PUT /api/bots/{id}/workspace-internet`` and the Technician's connect alike (docs/plans/2026-11-18-roost-technician.md,
Task 4). The keeper recreates the workspace first, under the bot's workspace lock (its files are kept); then the
switch is stored and the ``bot_updated`` frame published. ``DeskUnavailable`` leaves the stored switch unchanged."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Protocol

from roost.bots.models import Bot
from roost.bots.service import bot_out
from roost.desk import Desk


class _Bots(Protocol):
    async def set_workspace_internet(self, user_id: str, bot_id: str, on: bool) -> Bot | None: ...


class _Events(Protocol):
    async def publish(self, user_id: str, frame: dict) -> Any: ...


DeskFor = Callable[..., Desk]          # DeskFactory.for_bot: (bot_id, computer)
LockFor = Callable[[str], asyncio.Lock]   # ProgramLimits.lock: the bot's workspace lock


class WorkspaceInternet:
    def __init__(self, bots: _Bots, desks: DeskFor, lock_for: LockFor, events: _Events) -> None:
        self._bots, self._desks, self._lock_for, self._events = bots, desks, lock_for, events

    async def switch(self, user_id: str, bot: Bot, on: bool, *, activity: str | None = None) -> Bot | None:
        """The bot with the switch stored, or ``None`` when it is not this user's. ``activity`` is the bot's status
        word for the frame (the route knows it; a tool passes none)."""
        desk = self._desks(bot.id, bot.computer)
        async with self._lock_for(bot.id):
            await desk.set_workspace_internet(on)
        updated = await self._bots.set_workspace_internet(user_id, bot.id, on)
        if updated is not None:
            await self._events.publish(user_id, {"type": "bot_updated", "bot": bot_out(updated, activity)})
        return updated
