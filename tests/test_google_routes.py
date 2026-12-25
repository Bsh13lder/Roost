"""The Google routes (Google mail and Drive, task 2): app codes, connect, the callback, accounts, disconnect.
Google is an ``httpx.MockTransport``; no response ever holds a token or the app's second code."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from roost.config import load_config
from roost.constants import GOOGLE_SCOPE_DRIVE_FILE, GOOGLE_SCOPE_GMAIL_MODIFY
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.google.models import GoogleAccount
from roost.google.views import sign_in_again_in_days
from roost.google.wiring import wire_google

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
CLIENT_ID = "123456789-abcdefghij0123.apps.googleusercontent.com"
SECRET = "GOCSPX-super-secret-value"
REFRESH = "1//refresh-token-very-secret"
ACCESS = "ya29.access-token-very-secret"
BAD_ID = "That doesn't look like a Google app's first code. It ends in .apps.googleusercontent.com."


class FakeGoogle:
    def __init__(self) -> None:
        self.revoked: list[str] = []
        self.revoke_status = 200
        self.email = "me@gmail.com"

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
                                             "scope": f"openid email {GOOGLE_SCOPE_DRIVE_FILE}"})
        if request.url.path == "/v1/userinfo":
            return httpx.Response(200, json={"email": self.email, "email_verified": True})
        if request.url.path == "/revoke":
            self.revoked.append(parse_qs(request.content.decode())["token"][0])
            return httpx.Response(self.revoke_status, json={})
        return httpx.Response(404)


def _client(google: FakeGoogle, name: str = "alice", app=None) -> tuple[TestClient, str]:
    if app is None:
        app = create_app()
        wire_google(app, load_config(), transport=httpx.MockTransport(google.handler))
    c = TestClient(app, follow_redirects=False)
    r = c.post("/api/auth/register", json={"username": name, "password": "pw-123456"}, headers=ORIGIN)
    assert r.status_code == 201
    return c, c.get("/api/bots").json()[0]["id"]


def _codes(c: TestClient) -> None:
    r = c.put("/api/google/app", json={"client_id": CLIENT_ID, "client_secret": SECRET}, headers=ORIGIN)
    assert r.status_code == 200, r.text


def _connect(c: TestClient, **body) -> dict[str, str]:
    r = c.post("/api/google/connect", json={"gmail": False, "drive": True} | body, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}


def _signed_in(c: TestClient) -> dict:
    q = _connect(c)
    r = c.get("/api/google/callback", params={"state": q["state"], "code": "the-code"})
    assert r.status_code == 303 and r.headers["location"] == "/?google=connected"
    return c.get("/api/google").json()["accounts"][0]


def test_google_lists_the_app_hint_and_redirect_address():
    c, _ = _client(FakeGoogle())
    empty = c.get("/api/google").json()
    assert empty == {"app": None, "redirect_uri": "http://127.0.0.1:18800/api/google/callback", "accounts": []}
    _codes(c)
    listed = c.get("/api/google")
    assert listed.json()["app"]["client_id_hint"] and SECRET not in listed.text
    assert CLIENT_ID not in listed.text


def test_a_bad_first_code_is_one_plain_sentence_never_the_input():
    c, _ = _client(FakeGoogle())
    r = c.put("/api/google/app", json={"client_id": "nope", "client_secret": SECRET}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"] == BAD_ID and SECRET not in r.text
    r = c.put("/api/google/app", json={"client_id": CLIENT_ID, "client_secret": ""}, headers=ORIGIN)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert c.put("/api/google/app", content=b"{", headers=ORIGIN).status_code == 422


def test_writes_need_the_origin_and_reads_need_a_session():
    c, _ = _client(FakeGoogle())
    assert c.put("/api/google/app", json={"client_id": CLIENT_ID, "client_secret": SECRET}).status_code == 403
    assert c.post("/api/google/connect", json={"gmail": True, "drive": False}).status_code == 403
    anon = TestClient(c.app)
    assert anon.get("/api/google").status_code == 401


def test_connect_without_codes_is_plain():
    c, _ = _client(FakeGoogle())
    r = c.post("/api/google/connect", json={"gmail": True, "drive": False}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"] == "Add your Google app's two codes first."


def test_finish_stores_the_account_and_never_returns_the_token():
    google = FakeGoogle()
    c, bot_id = _client(google)
    events: list[dict] = []
    c.app.state.events.add_listener(lambda user_id, frame: events.append(frame))
    _codes(c)
    seen: list[str] = []
    q = _connect(c, name="Work")
    r = c.get("/api/google/callback", params={"state": q["state"], "code": "the-code"})
    seen.append(r.text + str(r.headers))
    assert r.status_code == 303 and r.headers["location"] == "/?google=connected"
    listed = c.get("/api/google")
    seen.append(listed.text)
    account = listed.json()["accounts"][0]
    assert account == {"id": account["id"], "name": "Work", "email": "me@gmail.com", "gmail": False, "drive": True,
                       "bot_ids": [bot_id], "state": "ok", "sign_in_again_in_days": None}
    changed = [e for e in events if e.get("type") == "google_changed"]
    assert len(changed) == 2          # the codes saved, then the account added
    seen.append(repr(events))
    for text in seen:
        for secret in (ACCESS, REFRESH, SECRET, "the-code"):
            assert secret not in text


def test_a_used_or_old_state_is_refused_plainly():
    c, _ = _client(FakeGoogle())
    _codes(c)
    q = _connect(c)
    assert c.get("/api/google/callback", params={"state": q["state"], "code": "c"}).status_code == 303
    again = c.get("/api/google/callback", params={"state": q["state"], "code": "c"})
    assert again.status_code == 303 and again.headers["location"] == "/?google=failed&why=expired"
    assert c.get("/api/google/callback").headers["location"] == "/?google=failed&why=expired"
    assert len(c.get("/api/google").json()["accounts"]) == 1


def test_google_says_no():
    c, _ = _client(FakeGoogle())
    _codes(c)
    q = _connect(c)
    r = c.get("/api/google/callback", params={"state": q["state"], "error": "access_denied"})
    assert r.status_code == 303 and r.headers["location"] == "/?google=failed&why=denied"
    assert c.get("/api/google").json()["accounts"] == []
    used = c.get("/api/google/callback", params={"state": q["state"], "code": "c"})
    assert used.headers["location"] == "/?google=failed&why=expired"
    other = _connect(c)
    r = c.get("/api/google/callback", params={"state": other["state"], "error": "server_error"})
    assert r.headers["location"] == "/?google=failed&why=failed"


def test_the_callback_needs_no_session_cookie():
    google = FakeGoogle()
    c, _ = _client(google)
    _codes(c)
    q = _connect(c)
    bare = TestClient(c.app, follow_redirects=False)
    r = bare.get("/api/google/callback", params={"state": q["state"], "code": "c"})
    assert r.status_code == 303 and r.headers["location"] == "/?google=connected"
    assert len(c.get("/api/google").json()["accounts"]) == 1


def test_a_failing_google_exchange_redirects_as_failed():
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "backend_error"})

    app = create_app()
    wire_google(app, load_config(), transport=httpx.MockTransport(broken))
    c, _ = _client(FakeGoogle(), app=app)
    _codes(c)
    q = _connect(c)
    r = c.get("/api/google/callback", params={"state": q["state"], "code": "c"})
    assert r.headers["location"] == "/?google=failed&why=failed"


def test_rename_and_switch_bots():
    c, bot_id = _client(FakeGoogle())
    _codes(c)
    account = _signed_in(c)
    r = c.patch(f"/api/google/accounts/{account['id']}", json={"name": "Personal", "bot_ids": []}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["name"] == "Personal" and r.json()["bot_ids"] == []
    r = c.patch(f"/api/google/accounts/{account['id']}", json={"bot_ids": [bot_id]}, headers=ORIGIN)
    assert r.json()["bot_ids"] == [bot_id] and r.json()["name"] == "Personal"
    r = c.patch(f"/api/google/accounts/{account['id']}", json={"bot_ids": ["not-a-bot"]}, headers=ORIGIN)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    r = c.patch(f"/api/google/accounts/{account['id']}", json={"name": " "}, headers=ORIGIN)
    assert r.status_code == 422


def test_reconnect_sends_the_accounts_address_as_a_hint():
    c, _ = _client(FakeGoogle())
    _codes(c)
    account = _signed_in(c)
    q = _connect(c, account_id=account["id"])
    assert q["login_hint"] == "me@gmail.com"
    r = c.post("/api/google/connect", json={"gmail": True, "drive": False, "account_id": "nope"}, headers=ORIGIN)
    assert r.status_code == 404


def test_disconnect_revokes_and_deletes_even_if_revoke_fails():
    google = FakeGoogle()
    c, _ = _client(google)
    _codes(c)
    account = _signed_in(c)
    google.revoke_status = 400
    assert c.delete(f"/api/google/accounts/{account['id']}", headers=ORIGIN).status_code == 204
    assert google.revoked == [REFRESH]
    assert c.get("/api/google").json()["accounts"] == []
    assert c.delete(f"/api/google/accounts/{account['id']}", headers=ORIGIN).status_code == 404


def test_another_users_account_is_404():
    google = FakeGoogle()
    c, _ = _client(google)
    _codes(c)
    account = _signed_in(c)
    # Registration is closed after the first user; bob is made directly and logs in.
    asyncio.run(register_user(load_config(), "bob", "pw-123456"))
    bob = TestClient(c.app)
    assert bob.post("/api/auth/login", json={"username": "bob", "password": "pw-123456"},
                    headers=ORIGIN).status_code == 200
    path = f"/api/google/accounts/{account['id']}"
    assert bob.patch(path, json={"name": "Mine"}, headers=ORIGIN).status_code == 404
    assert bob.delete(path, headers=ORIGIN).status_code == 404
    assert bob.get("/api/google").json()["accounts"] == []
    assert google.revoked == []
    assert c.get("/api/google").json()["accounts"][0]["name"] == account["name"]


def _account(days_old: float, *, lasting: bool, state: str = "ok") -> GoogleAccount:
    when = (datetime(2026, 12, 18, 12, tzinfo=timezone.utc) - timedelta(days=days_old)).isoformat()
    return GoogleAccount(id="a", name="Me", email="me@gmail.com", scopes=(GOOGLE_SCOPE_GMAIL_MODIFY,),
                         bot_ids=(), signed_in_at=when, lasting=lasting, state=state, expired_told_at=None,
                         created_at=when)


def test_sign_in_again_in_days():
    now = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
    assert sign_in_again_in_days(_account(6, lasting=False), now) == 1
    assert sign_in_again_in_days(_account(6, lasting=True), now) is None
    assert sign_in_again_in_days(_account(2, lasting=False), now) is None
    assert sign_in_again_in_days(_account(5, lasting=False), now) == 2
    assert sign_in_again_in_days(_account(9, lasting=False), now) == 0
    assert sign_in_again_in_days(_account(6, lasting=False, state="expired"), now) is None


def test_disconnect_still_deletes_when_the_revoke_step_breaks(caplog):
    c, _ = _client(FakeGoogle())
    _codes(c)
    account = _signed_in(c)

    async def broken(user_id, account_id):
        raise ValueError("unsealable " + REFRESH)

    c.app.state.google_auth.revoke = broken
    assert c.delete(f"/api/google/accounts/{account['id']}", headers=ORIGIN).status_code == 204
    assert c.get("/api/google").json()["accounts"] == []
    assert "ValueError" in caplog.text and REFRESH not in caplog.text


def test_a_callback_that_breaks_after_the_exchange_is_failed_never_500(caplog):
    c, _ = _client(FakeGoogle())
    _codes(c)

    async def broken(*args, **kwargs):
        raise RuntimeError("store down " + REFRESH)

    c.app.state.google_store.upsert_account = broken
    q = _connect(c)
    r = c.get("/api/google/callback", params={"state": q["state"], "code": "c"})
    assert r.status_code == 303 and r.headers["location"] == "/?google=failed&why=failed"
    assert "RuntimeError" in caplog.text and REFRESH not in caplog.text


def test_an_old_state_with_an_error_is_expired():
    import time

    c, _ = _client(FakeGoogle())
    _codes(c)
    q = _connect(c)
    c.app.state.google_auth._clock = lambda: time.monotonic() + 601
    r = c.get("/api/google/callback", params={"state": q["state"], "error": "access_denied"})
    assert r.headers["location"] == "/?google=failed&why=expired"
