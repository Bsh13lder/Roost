"""A scripted Google for ``ROOST_GOOGLE=fake`` (the E2E): an ``httpx.MockTransport`` that never leaves the Mac.

Answers are looked up by (host, path) in ``FAKE_ROUTES``; Gmail is the small canned mailbox
of ``fake_mail.py`` and Drive the small one of ``fake_drive.py``. The sign-in always ends as
``owner@example.com``. Its tokens are fixed fake strings, not secrets."""

from __future__ import annotations

from typing import Callable, Mapping
from urllib.parse import parse_qs

import httpx

from roost.constants import (
    DRIVE_HOST,
    GMAIL_HOST,
    GOOGLE_REVOKE_PATH,
    GOOGLE_SCOPE_DRIVE_FILE,
    GOOGLE_SCOPE_EMAIL,
    GOOGLE_SCOPE_GMAIL_MODIFY,
    GOOGLE_SCOPE_GMAIL_SEND,
    GOOGLE_SCOPE_OPENID,
    GOOGLE_TOKEN_DEFAULT_LIFE_S,
    GOOGLE_TOKEN_HOST,
    GOOGLE_TOKEN_PATH,
    GOOGLE_USERINFO_HOST,
    GOOGLE_USERINFO_PATH,
)
from roost.google.fake_drive import FakeDrive, is_drive_path
from roost.google.fake_mail import FakeMailbox, is_gmail_path

FAKE_EMAIL = "owner@example.com"
FAKE_REFRESH_TOKEN = "fake-refresh-token"
FAKE_ACCESS_TOKEN = "fake-access-token"
_ALL_SCOPES = " ".join((GOOGLE_SCOPE_OPENID, GOOGLE_SCOPE_EMAIL, GOOGLE_SCOPE_GMAIL_MODIFY, GOOGLE_SCOPE_GMAIL_SEND,
                        GOOGLE_SCOPE_DRIVE_FILE))

Handler = Callable[[httpx.Request], httpx.Response]


def _form(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}


def _token(request: httpx.Request) -> httpx.Response:
    form = _form(request)
    if form.get("grant_type") == "authorization_code":
        return httpx.Response(200, json={"access_token": FAKE_ACCESS_TOKEN, "refresh_token": FAKE_REFRESH_TOKEN,
                                         "expires_in": GOOGLE_TOKEN_DEFAULT_LIFE_S, "scope": _ALL_SCOPES,
                                         "token_type": "Bearer"})
    if form.get("grant_type") == "refresh_token" and form.get("refresh_token") == FAKE_REFRESH_TOKEN:
        return httpx.Response(200, json={"access_token": FAKE_ACCESS_TOKEN, "expires_in": GOOGLE_TOKEN_DEFAULT_LIFE_S,
                                         "scope": _ALL_SCOPES, "token_type": "Bearer"})
    return httpx.Response(400, json={"error": "invalid_grant"})


def _userinfo(request: httpx.Request) -> httpx.Response:
    if request.headers.get("authorization") != f"Bearer {FAKE_ACCESS_TOKEN}":
        return httpx.Response(401, json={"error": "invalid_token"})
    return httpx.Response(200, json={"sub": "fake-owner", "email": FAKE_EMAIL, "email_verified": True})


def _revoke(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={})


FAKE_ROUTES: Mapping[tuple[str, str], Handler] = {
    (GOOGLE_TOKEN_HOST, GOOGLE_TOKEN_PATH): _token,
    (GOOGLE_TOKEN_HOST, GOOGLE_REVOKE_PATH): _revoke,
    (GOOGLE_USERINFO_HOST, GOOGLE_USERINFO_PATH): _userinfo,
}


def fake_google_transport(extra: Mapping[tuple[str, str], Handler] | None = None,
                          mailbox: FakeMailbox | None = None, drive: FakeDrive | None = None) -> httpx.MockTransport:
    """The scripted Google; ``mailbox`` (default: the canned one) answers Gmail and ``drive`` (default: an empty
    one) Drive, both for the fake access token alone."""
    routes = {**FAKE_ROUTES, **(extra or {})}
    box = mailbox if mailbox is not None else FakeMailbox.canned()
    files = drive if drive is not None else FakeDrive()

    def handle(request: httpx.Request) -> httpx.Response:
        handler = routes.get((request.url.host, request.url.path))
        host, path = request.url.host, request.url.path
        server = (box.answer if host == GMAIL_HOST and is_gmail_path(path)
                  else files.answer if host == DRIVE_HOST and is_drive_path(path) else None)
        if handler is None and server is not None:
            if request.headers.get("authorization") != f"Bearer {FAKE_ACCESS_TOKEN}":
                return httpx.Response(401, json={"error": {"code": 401, "status": "UNAUTHENTICATED"}})
            return server(request)
        if handler is None:
            return httpx.Response(404, json={"error": "not_found"})
        return handler(request)

    return httpx.MockTransport(handle)
