"""``BrainReader``: the hub's user-wide reads of memories and decisions, each row with its bot's name.

It reads through ``MemoryService`` and ``BotStore``; every query is the user's own. A bot id the user doesn't own
raises ``NoSuchBot`` (the route's 404)."""

from __future__ import annotations

from dataclasses import dataclass

from roost.bots.store import BotStore
from roost.brain.constants import BRAIN_DECISIONS_MAX, BRAIN_SCAN_MAX
from roost.brain.listing import matches, page_of, search_words
from roost.choices.decisions import DECISION_KIND, Decision, as_decision
from roost.memory.models import Memory
from roost.memory.service import MemoryService


class NoSuchBot(LookupError):
    """The bot isn't the user's."""


@dataclass(frozen=True)
class NamedMemory:
    memory: Memory
    bot_name: str | None          # None: About you, shared by every bot


@dataclass(frozen=True)
class NamedDecision:
    decision: Decision
    bot_id: str
    bot_name: str


@dataclass(frozen=True)
class MemoryPage:
    rows: tuple[NamedMemory, ...]
    total: int


@dataclass(frozen=True)
class MemoryQuery:
    bot_id: str | None = None
    kind: str | None = None
    words: str | None = None
    faded: bool = False
    limit: int = 100
    offset: int = 0


class BrainReader:
    def __init__(self, memories: MemoryService, bots: BotStore) -> None:
        self._memories = memories
        self._bots = bots

    async def _names(self, user_id: str, bot_id: str | None) -> dict[str, str]:
        names = {bot.id: bot.name for bot in await self._bots.list(user_id)}
        if bot_id is not None and bot_id not in names:
            raise NoSuchBot(bot_id)
        return names

    async def memories(self, user_id: str, query: MemoryQuery) -> MemoryPage:
        names = await self._names(user_id, query.bot_id)
        found = await self._memories.list_all(user_id, bot_id=query.bot_id, kind=query.kind, faded=query.faded,
                                              limit=BRAIN_SCAN_MAX)
        words = search_words(query.words)
        named = [NamedMemory(m, names.get(m.bot_id, "") if m.bot_id else None) for m in found if matches(m, words)]
        rows, total = page_of(named, limit=query.limit, offset=query.offset)
        return MemoryPage(rows=rows, total=total)

    async def decisions(self, user_id: str, bot_id: str | None = None) -> tuple[NamedDecision, ...]:
        names = await self._names(user_id, bot_id)
        found = await self._memories.list_all(user_id, bot_id=bot_id, kind=DECISION_KIND, limit=BRAIN_DECISIONS_MAX)
        return tuple(
            NamedDecision(decision, m.bot_id, names.get(m.bot_id, ""))
            for m in found if m.bot_id is not None and (decision := as_decision(m)) is not None
        )
