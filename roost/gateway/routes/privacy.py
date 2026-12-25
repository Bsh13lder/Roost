"""Private names over HTTP (docs/plans/2026-12-04-roost-private-names-design.md, Task 6):

- ``GET/POST /api/privacy/names``, ``PATCH/DELETE /api/privacy/names/{id}``: the names you list (a person or a
  business, with other spellings). Another user's name is a 404.
- ``GET/PUT /api/privacy/settings``: the Find names switch and the local name model's download state.
- ``GET /api/threads/{thread_id}/hidden``: What was hidden in a chat: name kinds only, never contact details or
  numbers (a chat's map holds no others).

Names are never logged."""

from __future__ import annotations

from typing import Final, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.privacy.constants import (
    NAME_KINDS,
    NAME_MAX_CHARS,
    NAME_NOTE_MAX_CHARS,
    NAME_VARIANTS_MAX,
    PLACEHOLDER_CLOSE,
    PLACEHOLDER_OPEN,
    UNLISTED_HIDDEN_KINDS,
)
from roost.privacy.model_files import NameModelDownload
from roost.privacy.names import ListedName, fold
from roost.privacy.sources import forget_kept
from roost.privacy.suggestions import SUGGESTION_GONE_TEXT, SuggestionStore
from roost.privacy.store import NameExists, NameInvalid, NameNotFound, NamesFull, PrivateNameStore

privacy_router = APIRouter(tags=["privacy"])

NAME_GONE_TEXT: Final = "That name isn't on your list."
NAME_EXISTS_TEXT: Final = "That name is already on your list."
NAMES_FULL_TEXT: Final = "Your list of private names is full. Remove one you no longer need first."
CHAT_GONE_TEXT: Final = "Chat not found."

NameKindIn = Literal["person", "business"]


class NameIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str
    name: str = Field(max_length=NAME_MAX_CHARS * 4)
    variants: tuple[str, ...] = Field(default=(), max_length=NAME_VARIANTS_MAX * 4)
    note: str = Field(default="", max_length=NAME_NOTE_MAX_CHARS)


class NamePatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str | None = None
    name: str | None = Field(default=None, max_length=NAME_MAX_CHARS * 4)
    variants: tuple[str, ...] | None = Field(default=None, max_length=NAME_VARIANTS_MAX * 4)
    note: str | None = Field(default=None, max_length=NAME_NOTE_MAX_CHARS)


class NameOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    kind: str
    name: str
    variants: list[str]
    note: str = ""


class SuggestionOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    seen: int


class HideIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    note: str = Field(default="", max_length=NAME_NOTE_MAX_CHARS)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    find_names: bool


class SettingsOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    find_names: bool
    model: Literal["missing", "downloading", "ready", "failed"]


class HiddenOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    placeholder: str
    kind: str
    value: str
    listed: bool


def name_out(entry: ListedName) -> NameOut:
    return NameOut(id=entry.id, kind=entry.kind, name=entry.name, variants=list(entry.variants), note=entry.note)


def _store(request: Request) -> PrivateNameStore:
    return request.app.state.private_names


def _model(request: Request) -> NameModelDownload:
    return request.app.state.name_model


@privacy_router.get("/api/privacy/names")
async def list_names(request: Request, user: CurrentUser) -> list[NameOut]:
    return [name_out(entry) for entry in await _store(request).list(user.id)]


@privacy_router.post("/api/privacy/names", status_code=201, dependencies=[RequireOrigin])
async def add_name(body: NameIn, request: Request, user: CurrentUser) -> NameOut:
    try:
        made = await _store(request).add(user.id, body.kind, body.name, body.variants, body.note)
        forget_kept(user.id)
        return name_out(made)
    except NameInvalid as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except NameExists:
        raise HTTPException(status_code=409, detail=NAME_EXISTS_TEXT) from None
    except NamesFull:
        raise HTTPException(status_code=409, detail=NAMES_FULL_TEXT) from None


@privacy_router.patch("/api/privacy/names/{name_id}", dependencies=[RequireOrigin])
async def edit_name(name_id: str, body: NamePatchIn, request: Request, user: CurrentUser) -> NameOut:
    try:
        edited = await _store(request).update(user.id, name_id, name=body.name, variants=body.variants,
                                              kind=body.kind, note=body.note)
        forget_kept(user.id)
        return name_out(edited)
    except NameNotFound:
        raise HTTPException(status_code=404, detail=NAME_GONE_TEXT) from None
    except NameInvalid as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except NameExists:
        raise HTTPException(status_code=409, detail=NAME_EXISTS_TEXT) from None


@privacy_router.delete("/api/privacy/names/{name_id}", status_code=204, dependencies=[RequireOrigin])
async def delete_name(name_id: str, request: Request, user: CurrentUser) -> None:
    try:
        await _store(request).delete(user.id, name_id)
        forget_kept(user.id)
    except NameNotFound:
        raise HTTPException(status_code=404, detail=NAME_GONE_TEXT) from None


@privacy_router.get("/api/privacy/settings")
async def get_settings(request: Request, user: CurrentUser) -> SettingsOut:
    return SettingsOut(find_names=await _store(request).find_names(user.id), model=_model(request).state)  # type: ignore[arg-type]


@privacy_router.put("/api/privacy/settings", dependencies=[RequireOrigin])
async def put_settings(body: SettingsIn, request: Request, user: CurrentUser) -> SettingsOut:
    await _store(request).set_find_names(user.id, body.find_names)
    forget_kept(user.id)
    if body.find_names:
        _model(request).start()
    return SettingsOut(find_names=body.find_names, model=_model(request).state)  # type: ignore[arg-type]


@privacy_router.get("/api/threads/{thread_id}/hidden")
async def hidden_in_thread(thread_id: str, request: Request, user: CurrentUser) -> list[HiddenOut]:
    if await request.app.state.talk.get_thread(user.id, thread_id) is None:
        raise HTTPException(status_code=404, detail=CHAT_GONE_TEXT)
    store = _store(request)
    mask = await store.thread_map(user.id, thread_id)
    listed = {fold(spelling) for entry in await store.list(user.id) for spelling in (entry.name, *entry.variants)}
    rows: list[HiddenOut] = []
    for placeholder, value in mask.by_placeholder:
        kind = placeholder[len(PLACEHOLDER_OPEN):-len(PLACEHOLDER_CLOSE)].rsplit(" ", 1)[0]
        is_listed = fold(value) in listed
        if kind in NAME_KINDS and (is_listed or kind in UNLISTED_HIDDEN_KINDS):   # what is still hidden now
            rows.append(HiddenOut(placeholder=placeholder, kind=kind, value=value, listed=is_listed))
    return rows


def _suggestions(request: Request) -> SuggestionStore:
    return SuggestionStore(_store(request))


@privacy_router.get("/api/privacy/suggestions")
async def list_suggestions(request: Request, user: CurrentUser) -> list[SuggestionOut]:
    store = _suggestions(request)
    await store.seed_from_maps(user.id)
    return [SuggestionOut(id=s.id, name=s.name, seen=s.seen) for s in await store.suggestions(user.id)]


@privacy_router.post("/api/privacy/suggestions/{suggestion_id}/hide", dependencies=[RequireOrigin])
async def hide_suggestion(suggestion_id: str, request: Request, user: CurrentUser, body: HideIn | None = None) -> NameOut:
    try:
        made = await _suggestions(request).hide_suggestion(user.id, suggestion_id, body.note if body else "")
        forget_kept(user.id)
        return name_out(made)
    except NameNotFound:
        raise HTTPException(status_code=404, detail=SUGGESTION_GONE_TEXT) from None
    except NameInvalid as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except NameExists:
        raise HTTPException(status_code=409, detail=NAME_EXISTS_TEXT) from None
    except NamesFull:
        raise HTTPException(status_code=409, detail=NAMES_FULL_TEXT) from None


@privacy_router.post("/api/privacy/suggestions/{suggestion_id}/dismiss", status_code=204, dependencies=[RequireOrigin])
async def dismiss_suggestion(suggestion_id: str, request: Request, user: CurrentUser) -> None:
    try:
        await _suggestions(request).dismiss_suggestion(user.id, suggestion_id)
    except NameNotFound:
        raise HTTPException(status_code=404, detail=SUGGESTION_GONE_TEXT) from None
