"""The Bot brain hub over HTTP: every bot's memories and decisions in one list, each row naming its bot.

- ``GET /api/brain/memories?bot_id=&kind=&q=&faded=&limit=&offset=``: About you once plus every bot's own
  memories (``bot_id`` keeps one bot's own), pinned first then newest; ``q`` is a word search done on the
  decrypted text and tags. ``{"memories": [...], "total", "limit", "offset"}``.
- ``GET /api/brain/decisions?bot_id=``: the options you picked, across bots. ``{"decisions": [...]}``. Forget is
  the memory's own ``DELETE /api/memories/{id}``.

Another user's bot id is 404; the reads are the user's own rows only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from roost.brain.constants import BRAIN_PAGE_DEFAULT, BRAIN_PAGE_MAX, BRAIN_QUERY_MAX_CHARS
from roost.brain.reader import BrainReader, MemoryQuery, NamedDecision, NamedMemory, NoSuchBot
from roost.constants import MAX_RECORD_ID_LENGTH
from roost.gateway.deps import CurrentUser
from roost.memory.models import MemoryKind, memory_out

brain_router = APIRouter(prefix="/api/brain", tags=["brain"])
BOT_NOT_FOUND_TEXT = "Bot not found"


def _reader(request: Request) -> BrainReader:
    return BrainReader(request.app.state.memories, request.app.state.bots)


def named_memory_out(row: NamedMemory) -> dict[str, Any]:
    return {**memory_out(row.memory), "bot_name": row.bot_name}


def named_decision_out(row: NamedDecision) -> dict[str, Any]:
    d = row.decision
    return {"id": d.memory_id, "bot_id": row.bot_id, "bot_name": row.bot_name, "question": d.question,
            "answer": d.answer, "decided_at": d.decided_at, "tainted": d.tainted}


@brain_router.get("/memories")
async def list_brain_memories(
    request: Request, user: CurrentUser,
    bot_id: str | None = Query(default=None, max_length=MAX_RECORD_ID_LENGTH),
    kind: MemoryKind | None = None,
    q: str | None = Query(default=None, max_length=BRAIN_QUERY_MAX_CHARS),
    faded: bool = False,
    limit: int = Query(default=BRAIN_PAGE_DEFAULT, ge=1, le=BRAIN_PAGE_MAX),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    query = MemoryQuery(bot_id=bot_id, kind=kind, words=q, faded=faded, limit=limit, offset=offset)
    try:
        page = await _reader(request).memories(user.id, query)
    except NoSuchBot:
        raise HTTPException(status_code=404, detail=BOT_NOT_FOUND_TEXT) from None
    return {"memories": [named_memory_out(r) for r in page.rows], "total": page.total, "limit": limit,
            "offset": offset}


@brain_router.get("/decisions")
async def list_brain_decisions(
    request: Request, user: CurrentUser,
    bot_id: str | None = Query(default=None, max_length=MAX_RECORD_ID_LENGTH),
) -> dict[str, Any]:
    try:
        rows = await _reader(request).decisions(user.id, bot_id)
    except NoSuchBot:
        raise HTTPException(status_code=404, detail=BOT_NOT_FOUND_TEXT) from None
    return {"decisions": [named_decision_out(r) for r in rows]}
