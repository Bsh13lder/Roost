"""Google sign-in (Google mail and Drive, task 2): state and PKCE, the token exchange, access tokens in memory,
and the fixed-host client. Google is an ``httpx.MockTransport`` here, never the network."""

from __future__ import annotations

import base64
import hashlib
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from roost.config import load_config
from roost.constants import (
    GOOGLE_PENDING_MAX,
    GOOGLE_SCOPE_DRIVE_FILE,
    GOOGLE_SCOPE_EMAIL,
    GOOGLE_SCOPE_GMAIL_MODIFY,
    GOOGLE_SCOPE_GMAIL_SEND,
    GOOGLE_SCOPE_OPENID,
)
from roost.db.connection import get_db_path, init_db
from roost.gateway.auth import register_user
from roost.google.fake import fake_google_transport
from roost.google.http import GoogleHttp
from roost.google.models import GoogleApp, GoogleRefused, NeedsSignIn, SignInExpired
from roost.google.oauth import GoogleAuth
from roost.google.store import GoogleStore
from roost.google.tokens import AccessTokens

CLIENT_ID = "123456789-abcdefghij0123.apps.googleusercontent.com"
SECRET = "GOCSPX-super-secret-value"
REFRESH = "1//refresh-token-very-secret"
ACCESS = "ya29.access-token-very-secret"
REDIRECT = "http://127.0.0.1:18800/api/google/callback"


class FakeGoogle:
    """A scripted Google: records every request and answers token, userinfo and revoke."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.refresh_answer: tuple[int, dict] = (200, {"access_token": ACCESS, "expires_in": 3600})
        self.email = "Jane.Doe@gmail.com"

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/token":
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                status, body = self.refresh_answer
                return httpx.Response(status, json=body)
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
                                             "scope": "openid email " + GOOGLE_SCOPE_GMAIL_MODIFY})
        if request.url.path == "/v1/userinfo":
            return httpx.Response(200, json={"email": self.email, "email_verified": True})
        return httpx.Response(404, json={"error": "not_found"})

    def forms(self, grant: str) -> list[dict[str, list[str]]]:
        forms = [parse_qs(r.content.decode()) for r in self.requests if r.url.path == "/token"]
        return [f for f in forms if f["grant_type"] == [grant]]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def user_id(cfg):
    return (await register_user(cfg, "alice", "pw-123456")).id


@pytest.fixture
def google():
    return FakeGoogle()


@pytest.fixture
def clock():
    return Clock()


async def _main_bot(user_id: str) -> str:
    return "bot-main"


@pytest.fixture
async def kit(cfg, user_id, google, clock):
    store = GoogleStore(cfg)
    await store.put_app(user_id, GoogleApp(CLIENT_ID, SECRET))
    http = GoogleHttp(httpx.MockTransport(google.handler))
    auth = GoogleAuth(store, http, redirect_uri=REDIRECT, main_bot=_main_bot, clock=clock)
    return store, http, auth


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def _signed_in(kit, user_id):
    store, _, auth = kit
    q = _query(await auth.start(user_id, name=None, gmail=True, drive=False))
    return await auth.finish(q["state"], "the-code")


def _set_signed_in_at(cfg, account_id: str, days_ago: float) -> None:
    when = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    con = sqlite3.connect(get_db_path(cfg))
    try:
        con.execute("UPDATE google_accounts SET signed_in_at = ? WHERE id = ?", (when, account_id))
        con.commit()
    finally:
        con.close()


async def test_start_builds_googles_address_with_pkce_and_state(kit, user_id, google):
    _, _, auth = kit
    url = await auth.start(user_id, name="Work", gmail=True, drive=False)
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    q = _query(url)
    assert q["client_id"] == CLIENT_ID and q["redirect_uri"] == REDIRECT and q["response_type"] == "code"
    assert q["access_type"] == "offline" and q["prompt"] == "consent" and q["include_granted_scopes"] == "true"
    assert q["code_challenge_method"] == "S256" and len(q["state"]) >= 32 and "login_hint" not in q
    assert q["scope"].split() == [GOOGLE_SCOPE_OPENID, GOOGLE_SCOPE_EMAIL, GOOGLE_SCOPE_GMAIL_MODIFY,
                                  GOOGLE_SCOPE_GMAIL_SEND]
    drive_only = _query(await auth.start(user_id, name=None, gmail=False, drive=True))
    assert drive_only["scope"].split() == [GOOGLE_SCOPE_OPENID, GOOGLE_SCOPE_EMAIL, GOOGLE_SCOPE_DRIVE_FILE]
    assert drive_only["state"] != q["state"] and drive_only["code_challenge"] != q["code_challenge"]
    await auth.finish(q["state"], "the-code")
    verifier = google.forms("authorization_code")[0]["code_verifier"][0]
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert digest == q["code_challenge"] and 43 <= len(verifier) <= 128


async def test_start_refuses_plainly_without_codes_or_boxes(cfg, user_id, google):
    store = GoogleStore(cfg)
    auth = GoogleAuth(store, GoogleHttp(httpx.MockTransport(google.handler)), redirect_uri=REDIRECT,
                      main_bot=_main_bot)
    with pytest.raises(GoogleRefused, match="Add your Google app's two codes first."):
        await auth.start(user_id, name=None, gmail=True, drive=True)
    await store.put_app(user_id, GoogleApp(CLIENT_ID, SECRET))
    with pytest.raises(GoogleRefused):
        await auth.start(user_id, name=None, gmail=False, drive=False)
    with pytest.raises(GoogleRefused):
        await auth.start(user_id, name="x" * 31, gmail=True, drive=False)


async def test_finish_stores_the_account_with_a_default_name(kit, user_id, google):
    store, _, auth = kit
    account = await _signed_in(kit, user_id)
    assert account.email == "Jane.Doe@gmail.com" and account.name == "Jane.Doe"
    assert account.bot_ids == ("bot-main",) and GOOGLE_SCOPE_GMAIL_MODIFY in account.scopes
    assert await store.refresh_token_of(user_id, account.id) == REFRESH
    assert ACCESS not in repr(account) and REFRESH not in repr(account)
    form = google.forms("authorization_code")[0]
    assert form["code"] == ["the-code"] and form["redirect_uri"] == [REDIRECT]
    userinfo = [r for r in google.requests if r.url.path == "/v1/userinfo"][0]
    assert userinfo.url.host == "openidconnect.googleapis.com"
    assert userinfo.headers["authorization"] == f"Bearer {ACCESS}"


async def test_reconnecting_hints_the_accounts_address_and_keeps_one_row(kit, user_id):
    store, _, auth = kit
    first = await _signed_in(kit, user_id)
    q = _query(await auth.start(user_id, name=None, gmail=True, drive=True, account_id=first.id))
    assert q["login_hint"] == "Jane.Doe@gmail.com"
    again = await auth.finish(q["state"], "code-2")
    assert again.id == first.id and len(await store.accounts(user_id)) == 1
    with pytest.raises(GoogleRefused):
        await auth.start(user_id, name=None, gmail=True, drive=False, account_id="nope")


async def test_a_used_or_old_state_is_refused_plainly(kit, user_id, clock):
    _, _, auth = kit
    q = _query(await auth.start(user_id, name=None, gmail=True, drive=False))
    await auth.finish(q["state"], "the-code")
    with pytest.raises(SignInExpired):
        await auth.finish(q["state"], "the-code")
    old = _query(await auth.start(user_id, name=None, gmail=True, drive=False))
    clock.now += 601
    with pytest.raises(SignInExpired):
        await auth.finish(old["state"], "the-code")
    with pytest.raises(SignInExpired):
        await auth.finish("never-made", "the-code")


async def test_at_most_twenty_pending_the_oldest_dropped(kit, user_id):
    _, _, auth = kit
    states = [_query(await auth.start(user_id, name=None, gmail=True, drive=False))["state"]
              for _ in range(GOOGLE_PENDING_MAX + 1)]
    with pytest.raises(SignInExpired):
        await auth.finish(states[0], "c")
    assert (await auth.finish(states[-1], "c")).email == "Jane.Doe@gmail.com"


async def test_access_token_is_kept_in_memory_until_shortly_before_expiry(kit, user_id, google, clock):
    store, http, _ = kit
    account = await _signed_in(kit, user_id)
    tokens = AccessTokens(store, http, clock=clock)
    assert await tokens.token_for(user_id, account.id) == ACCESS
    assert await tokens.token_for(user_id, account.id) == ACCESS
    assert len(google.forms("refresh_token")) == 1
    clock.now += 3600 - 59
    await tokens.token_for(user_id, account.id)
    assert len(google.forms("refresh_token")) == 2
    tokens.forget(account.id)
    await tokens.token_for(user_id, account.id)
    assert len(google.forms("refresh_token")) == 3
    form = google.forms("refresh_token")[0]
    assert form["refresh_token"] == [REFRESH] and form["client_secret"] == [SECRET]


async def test_invalid_grant_marks_the_account_and_says_sign_in_again(kit, user_id, google):
    store, http, _ = kit
    account = await _signed_in(kit, user_id)
    google.refresh_answer = (400, {"error": "invalid_grant", "error_description": "Token has been expired"})
    tokens = AccessTokens(store, http)
    with pytest.raises(NeedsSignIn) as caught:
        await tokens.token_for(user_id, account.id)
    assert caught.value.account_name == "Jane.Doe"
    assert "sign in again" in str(caught.value)
    assert (await store.account(user_id, account.id)).state == "expired"
    asked = len(google.forms("refresh_token"))
    with pytest.raises(NeedsSignIn):
        await tokens.token_for(user_id, account.id)
    assert len(google.forms("refresh_token")) == asked


async def test_a_refresh_after_seven_days_makes_it_lasting(cfg, kit, user_id):
    store, http, _ = kit
    account = await _signed_in(kit, user_id)
    tokens = AccessTokens(store, http)
    await tokens.token_for(user_id, account.id)
    assert not (await store.account(user_id, account.id)).lasting
    tokens.forget(account.id)
    _set_signed_in_at(cfg, account.id, days_ago=7.5)
    await tokens.token_for(user_id, account.id)
    assert (await store.account(user_id, account.id)).lasting


async def test_tokens_and_secret_are_redacted_from_logs(kit, user_id, google, caplog):
    store, http, _ = kit
    account = await _signed_in(kit, user_id)
    google.refresh_answer = (500, {"error": "backend_error", "echo": f"{REFRESH} {SECRET} {ACCESS}"})
    tokens = AccessTokens(store, http)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(GoogleRefused):
            await tokens.token_for(user_id, account.id)
    logged = caplog.text + " ".join(repr(r.args) for r in caplog.records)
    assert caplog.records, "a failing refresh should leave a log line"
    for secret in (REFRESH, SECRET, ACCESS):
        assert secret not in logged


async def test_revoke_says_whether_google_took_it(kit, user_id, google):
    _, _, auth = kit
    account = await _signed_in(kit, user_id)
    assert await auth.revoke(user_id, account.id) is False      # the scripted Google 404s /revoke
    revoke = [r for r in google.requests if r.url.path == "/revoke"][0]
    assert revoke.url.host == "oauth2.googleapis.com" and parse_qs(revoke.content.decode())["token"] == [REFRESH]


async def test_only_fixed_hosts(google):
    http = GoogleHttp(httpx.MockTransport(google.handler))
    for host in ("evil.example.com", "accounts.google.com", "gmail.googleapis.com.evil.com", "127.0.0.1"):
        with pytest.raises(GoogleRefused):
            await http.request("GET", host, "/x", token="t")
        with pytest.raises(GoogleRefused):
            await http.post_form(host, "/token", {"a": "b"})
    answer = await http.request("GET", "gmail.googleapis.com", "/gmail/v1/users/me/profile", token="t")
    assert answer.status_code == 404 and google.requests[-1].url.scheme == "https"


async def test_a_body_over_the_cap_is_refused(monkeypatch):
    import roost.google.http as module

    monkeypatch.setattr(module, "GOOGLE_RESPONSE_MAX_BYTES", 10)
    http = GoogleHttp(httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 50)))
    with pytest.raises(GoogleRefused):
        await http.request("GET", "www.googleapis.com", "/drive/v3/files", token="t")


async def test_an_unreachable_google_is_one_plain_sentence():
    def down(request):
        raise httpx.ConnectError("boom with secret " + SECRET)

    http = GoogleHttp(httpx.MockTransport(down))
    with pytest.raises(GoogleRefused) as caught:
        await http.post_form("oauth2.googleapis.com", "/token", {"client_secret": SECRET})
    assert SECRET not in str(caught.value)


async def test_the_fake_google_signs_in_owner_at_example_com(cfg, user_id):
    store = GoogleStore(cfg)
    await store.put_app(user_id, GoogleApp(CLIENT_ID, SECRET))
    http = GoogleHttp(fake_google_transport())
    auth = GoogleAuth(store, http, redirect_uri=REDIRECT, main_bot=_main_bot, fake_consent=True)
    url = await auth.start(user_id, name=None, gmail=True, drive=True)
    assert url.startswith(REDIRECT + "?")
    q = _query(url)
    account = await auth.finish(q["state"], q["code"])
    assert account.email == "owner@example.com" and account.name == "Owner"
    assert await AccessTokens(store, http).token_for(user_id, account.id)
    assert await auth.revoke(user_id, account.id) is True


async def test_a_missing_refresh_token_says_sign_in_again(kit, user_id, monkeypatch):
    store, http, _ = kit
    account = await _signed_in(kit, user_id)

    async def none(user_id, account_id):
        return None

    monkeypatch.setattr(store, "refresh_token_of", none)
    with pytest.raises(NeedsSignIn) as caught:
        await AccessTokens(store, http).token_for(user_id, account.id)
    assert caught.value.account_name == "Jane.Doe"
