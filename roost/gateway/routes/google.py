"""Google accounts (Google mail and Drive, task 2).

- ``GET /api/google``: the app's hint (never its codes), the redirect address to paste into Google, the accounts.
- ``PUT /api/google/app`` ``{client_id, client_secret}``: your Google app's two codes, sealed; the second is
  write-only.
- ``POST /api/google/connect`` ``{name?, gmail, drive, account_id?}`` → ``{url}``: Google's sign-in address.
- ``GET /api/google/callback?state&code|error``: Google sends the browser back here. It has no session cookie
  (``SameSite=Strict``) and no Origin, so it trusts the one-time ``state`` alone, and always answers 303 to
  ``/?google=connected`` or ``/?google=failed&why=<expired|denied|failed>``.
- ``PATCH /api/google/accounts/{id}`` ``{name?, bot_ids?}``; ``DELETE /api/google/accounts/{id}`` (revokes at
  Google, then deletes; a failed revoke still deletes) → 204.

Bodies are parsed here, not by FastAPI, whose own 422 echoes the request (the second code included). Every route
but the callback has ``CurrentUser`` and every write ``RequireOrigin``; another user's account is a 404. Each
change publishes ``google_changed``."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from roost.constants import GOOGLE_CLIENT_ID_RE, GOOGLE_CLIENT_SECRET_MAX
from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.google.models import GoogleApp, GoogleRefused, SignInExpired
from roost.google.views import account_out, client_id_hint

logger = logging.getLogger(__name__)

google_router = APIRouter(prefix="/api/google", tags=["google"])

BAD_ID = "That doesn't look like a Google app's first code. It ends in .apps.googleusercontent.com."
BAD_SECRET = "That doesn't look like a Google app's second code."
BAD_BODY = "Something in that form is not right. Check the fields and try again."
NOT_FOUND = "That Google account isn't in Roost."
NOT_A_BOT = "One of those bots isn't yours."
_BODY_MAX_BYTES = 4096
_OUR_SENTENCES = frozenset({BAD_ID, BAD_SECRET})
_NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
_CLIENT_ID = re.compile(GOOGLE_CLIENT_ID_RE)


class AppIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    client_id: str
    client_secret: str = Field(repr=False)

    @field_validator("client_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not _CLIENT_ID.match(v.strip()):
            raise ValueError(BAD_ID)
        return v.strip()

    @field_validator("client_secret")
    @classmethod
    def _secret(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned or len(cleaned) > GOOGLE_CLIENT_SECRET_MAX or any(ch.isspace() for ch in cleaned):
            raise ValueError(BAD_SECRET)
        return cleaned


class ConnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str | None = None
    gmail: bool = False
    drive: bool = False
    account_id: str | None = None


class AccountPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str | None = None
    bot_ids: tuple[str, ...] | None = None


async def _parse(request: Request, model: type[BaseModel]) -> Any:
    """The body as ``model``, or a 422 with one plain sentence (never the input)."""
    raw = await request.body()
    try:
        if len(raw) > _BODY_MAX_BYTES:
            raise ValueError
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=422, detail=BAD_BODY) from None
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail=BAD_BODY)
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        first = exc.errors(include_input=False, include_url=False)[0]
        message = str(first.get("msg", "")).removeprefix("Value error, ")
        raise HTTPException(status_code=422, detail=message if message in _OUR_SENTENCES else BAD_BODY) from None


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _changed(request: Request, user_id: str) -> None:
    await request.app.state.events.publish(user_id, {"type": "google_changed"})


async def _own_account(request: Request, user_id: str, account_id: str):
    account = await request.app.state.google_store.account(user_id, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return account


@google_router.get("")
async def google_overview(request: Request, user: CurrentUser) -> dict[str, Any]:
    store = request.app.state.google_store
    app = await store.get_app(user.id)
    now = _now()
    return {
        "app": None if app is None else {"client_id_hint": client_id_hint(app.client_id)},
        "redirect_uri": request.app.state.google_auth.redirect_uri,
        "accounts": [account_out(a, now) for a in await store.accounts(user.id)],
    }


@google_router.put("/app", dependencies=[RequireOrigin])
async def put_app(request: Request, user: CurrentUser) -> dict[str, Any]:
    body: AppIn = await _parse(request, AppIn)
    await request.app.state.google_store.put_app(user.id, GoogleApp(body.client_id, body.client_secret))
    await _changed(request, user.id)
    return {"app": {"client_id_hint": client_id_hint(body.client_id)}}


@google_router.post("/connect", dependencies=[RequireOrigin])
async def connect(request: Request, user: CurrentUser) -> dict[str, str]:
    body: ConnectIn = await _parse(request, ConnectIn)
    if body.account_id is not None:
        await _own_account(request, user.id, body.account_id)
    try:
        url = await request.app.state.google_auth.start(
            user.id, name=body.name, gmail=body.gmail, drive=body.drive, account_id=body.account_id)
    except GoogleRefused as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"url": url}


def _back(outcome: str) -> RedirectResponse:
    target = "/?google=connected" if outcome == "connected" else f"/?google=failed&why={outcome}"
    return RedirectResponse(target, status_code=303, headers=_NO_STORE)


@google_router.get("/callback")
async def callback(request: Request, state: str | None = None, code: str | None = None,
                   error: str | None = None) -> RedirectResponse:
    auth = request.app.state.google_auth
    user_id = auth.user_for(state) if state else None
    if user_id is None:
        if state:
            auth.drop(state)
        return _back("expired")
    if error is not None or not code:
        auth.drop(state)
        return _back("denied" if error == "access_denied" else "failed")
    try:
        account = await auth.finish(state, code)
    except SignInExpired:
        return _back("expired")
    except Exception as exc:   # a store or main-bot failure too: never a 500, and never the error's text
        logger.warning("A Google sign-in did not finish: %s", type(exc).__name__)
        return _back("failed")
    request.app.state.google_tokens.forget(account.id)
    await _changed(request, user_id)
    return _back("connected")


@google_router.patch("/accounts/{account_id}", dependencies=[RequireOrigin])
async def change_account(account_id: str, request: Request, user: CurrentUser) -> dict[str, Any]:
    body: AccountPatch = await _parse(request, AccountPatch)
    store = request.app.state.google_store
    account = await _own_account(request, user.id, account_id)
    if body.bot_ids is not None:
        for bot_id in body.bot_ids:
            if await request.app.state.bots.get(user.id, bot_id) is None:
                raise HTTPException(status_code=422, detail=NOT_A_BOT)
    try:
        if body.name is not None:
            account = await store.rename(user.id, account_id, body.name) or account
        if body.bot_ids is not None:
            account = await store.set_bots(user.id, account_id, body.bot_ids) or account
    except GoogleRefused as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    await _changed(request, user.id)
    return account_out(account, _now())


@google_router.delete("/accounts/{account_id}", status_code=204, dependencies=[RequireOrigin])
async def disconnect(account_id: str, request: Request, user: CurrentUser) -> Response:
    await _own_account(request, user.id, account_id)
    try:
        revoked = await request.app.state.google_auth.revoke(user.id, account_id)
    except Exception as exc:   # e.g. a token that won't unseal: the account is still removed
        logger.warning("A Google revoke failed: %s", type(exc).__name__)
        revoked = False
    if not revoked:
        logger.info("Google didn't take a revoke; the account is removed from Roost anyway")
    await request.app.state.google_store.delete(user.id, account_id)
    request.app.state.google_tokens.forget(account_id)
    await _changed(request, user.id)
    return Response(status_code=204)
