"""Builds Google's shared pieces on ``app.state`` (kept out of ``roost/gateway/app.py``):
``google_store``, ``google_http``, ``google_auth``, ``google_tokens`` and ``google_parts`` (the bots' tools). ``ROOST_GOOGLE=fake`` swaps Google for
the scripted one (``roost/google/fake.py``); tests pass their own ``transport``."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx
from fastapi import FastAPI

from roost.bots.main_bot import ensure_main_bot
from roost.config import RoostConfig
from roost.constants import GOOGLE_CALLBACK_PATH, GOOGLE_ENV, GOOGLE_FAKE_MODE
from roost.google.fake import fake_google_transport
from roost.google.http import GoogleHttp
from roost.google.oauth import GoogleAuth
from roost.google.store import GoogleStore
from roost.google.tokens import AccessTokens


@dataclass(frozen=True)
class GoogleParts:
    """What the bots' Google tools share with the routes: one store, one client and the in-memory tokens."""

    store: GoogleStore
    http: GoogleHttp
    tokens: AccessTokens


def _fake() -> bool:
    return os.environ.get(GOOGLE_ENV, "").strip().lower() == GOOGLE_FAKE_MODE


def google_parts_for(config: RoostConfig) -> GoogleParts:
    """Fresh parts for a runner built without the app (tests, scripts): the scripted Google in fake mode."""
    store = GoogleStore(config)
    http = GoogleHttp(fake_google_transport() if _fake() else None)
    return GoogleParts(store, http, AccessTokens(store, http))


def redirect_uri_for(config: RoostConfig) -> str:
    """Where Google sends the browser back: always the Mac's own 127.0.0.1 and the gateway's port."""
    return f"http://127.0.0.1:{config.port}{GOOGLE_CALLBACK_PATH}"


def wire_google(app: FastAPI, config: RoostConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
    fake = _fake()
    if transport is None and fake:
        transport = fake_google_transport()
    store = GoogleStore(config)
    http = GoogleHttp(transport)
    bots = app.state.bots

    async def main_bot(user_id: str) -> str:
        return (await ensure_main_bot(bots, user_id)).bot.id

    app.state.google_store = store
    app.state.google_http = http
    app.state.google_auth = GoogleAuth(store, http, redirect_uri=redirect_uri_for(config), main_bot=main_bot,
                                       fake_consent=fake)
    app.state.google_tokens = AccessTokens(store, http)
    app.state.google_parts = GoogleParts(store, http, app.state.google_tokens)
