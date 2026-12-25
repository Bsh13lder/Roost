"""Files sent to bots (docs/plans/2026-12-17-roost-files-to-bots): ``POST /api/threads/{thread_id}/files`` keeps
one file sealed until a message carries it; ``GET /api/files/{id}`` serves it back. Another user's thread or file
is a 404."""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile

from roost.constants import (
    CHAT_FILE_MAX_BYTES,
    CHAT_FILE_UPLOAD_WINDOW_S,
    CHAT_FILE_UPLOADS_PER_WINDOW,
)
from roost.files.kinds import CANT_READ_TEXT, sniff_kind
from roost.files.names import clean_name
from roost.files.store import FileDamaged
from roost.gateway.deps import CurrentUser, RequireOrigin

files_router = APIRouter(tags=["files"])
THREAD_NOT_FOUND = "Thread not found"
FILE_NOT_FOUND = "File not found"
CANT_OPEN_TEXT = "Roost couldn't open this file."
logger = logging.getLogger(__name__)
TOO_BIG_TEXT = f"That file is bigger than {CHAT_FILE_MAX_BYTES // (1024 * 1024)} MB."
TOO_MANY_TEXT = "That's a lot of files at once. Send these first, then add more."
PICTURE_TEXT = "Send pictures with Add a picture."
_CHUNK = 1024 * 1024


async def _capped(file: UploadFile) -> bytes:
    pieces: list[bytes] = []
    size = 0
    while piece := await file.read(_CHUNK):
        size += len(piece)
        if size > CHAT_FILE_MAX_BYTES:
            raise HTTPException(status_code=413, detail=TOO_BIG_TEXT)
        pieces.append(piece)
    return b"".join(pieces)


@files_router.post("/api/threads/{thread_id}/files", dependencies=[RequireOrigin])
async def upload_file(thread_id: str, request: Request, user: CurrentUser, file: UploadFile):
    state = request.app.state
    if await state.talk.get_thread(user.id, thread_id) is None:
        raise HTTPException(status_code=404, detail=THREAD_NOT_FOUND)
    if await state.files.loose_since(user.id, thread_id, CHAT_FILE_UPLOAD_WINDOW_S) >= CHAT_FILE_UPLOADS_PER_WINDOW:
        raise HTTPException(status_code=429, detail=TOO_MANY_TEXT)
    data = await _capped(file)
    name = clean_name(file.filename)
    kind = sniff_kind(name, data)
    if kind is None:
        raise HTTPException(status_code=415, detail=CANT_READ_TEXT)
    if kind == "image":   # a picture goes the picture way, where the bot sees it
        raise HTTPException(status_code=415, detail=PICTURE_TEXT)
    stored = await state.files.add(user.id, thread_id, name, kind, data)
    return stored.meta.to_json()


@files_router.get("/api/files/{file_id}")
async def get_file(file_id: str, request: Request, user: CurrentUser) -> Response:
    try:
        stored = await request.app.state.files.get(user.id, file_id)
    except FileDamaged:
        logger.error("File %s of user %s is damaged", file_id, user.id)
        raise HTTPException(status_code=500, detail=CANT_OPEN_TEXT) from None
    if stored is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    return Response(content=stored.data, media_type=stored.mime, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(stored.meta.name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
