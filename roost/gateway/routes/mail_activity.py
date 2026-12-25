"""``POST /api/mail-activity/{message_id}/undo``: the Undo of a Gmail activity line (Google mail and Drive, task 4),
at once and with no card, mirroring the Mac's ``POST /api/mac/activity/{message_id}/undo``.

It needs a login and the Origin check. Another user's line, or a message that is no mail activity line, is a 404; a
line already undone is a 409 ("Already undone."), and so is any other plain refusal; Gmail away is a 503. Only this
route runs an Undo: a bot never can."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.google.mail_activity import MailUndo, UndoRefused
from roost.talk.store import message_out

mail_activity_router = APIRouter(prefix="/api/mail-activity", tags=["google"])

_NOT_FOUND = "That line was not found."


class MailUndoOut(BaseModel):
    message: dict


@mail_activity_router.post("/{message_id}/undo", dependencies=[RequireOrigin])
async def undo_mail_activity(message_id: str, request: Request, user: CurrentUser) -> MailUndoOut:
    state = request.app.state
    undo = MailUndo(state.google_parts, state.talk, state.events)
    try:
        said = await undo.undo(user.id, message_id)
    except UndoRefused as exc:
        raise HTTPException(status_code=503 if exc.away else 409, detail=str(exc)) from None
    if said is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return MailUndoOut(message=message_out(said))
