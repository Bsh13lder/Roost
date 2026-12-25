"""Private mode (privacy P4, owner 2026-11-14): ``PUT /api/bots/{bot_id}/private-mode`` turns it on or off.

On, the bot's runs send no memories, only its newest messages and no chat summary, and nothing after a run (memory
capture, the summary) asks a model about the chat (``roost/memory/hooks.py``, ``roost/talk/turn.py``). Another user's
bot is a 404; a body that isn't ``{"on": true|false}`` is a 422."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StrictBool

from roost.bots.service import bot_out
from roost.gateway.deps import CurrentUser, RequireOrigin

private_mode_router = APIRouter(tags=["bots"])


class PrivateModeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: StrictBool


@private_mode_router.put("/api/bots/{bot_id}/private-mode", dependencies=[RequireOrigin])
async def set_private_mode(bot_id: str, body: PrivateModeIn, request: Request, user: CurrentUser):
    updated = await request.app.state.bots.set_private_mode(user.id, bot_id, body.on)
    if updated is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    out = bot_out(updated, request.app.state.activity_board.get(updated.id))
    await request.app.state.events.publish(user.id, {"type": "bot_updated", "bot": out})
    return out
