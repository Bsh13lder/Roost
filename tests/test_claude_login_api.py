"""``/api/claude-login``: Settings → Claude on the phone (owner, 2026-11-12)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from roost.gateway.app import create_app
from roost.llm.claude_login import BAD_CODE_TEXT, ClaudeLoginError

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
BAD_O = {"Origin": "http://evil.example"}
_LINK = "https://claude.com/cai/oauth/authorize?code=true&state=s"


class _FakeLogin:
    def __init__(self) -> None:
        self.codes: list[str] = []
        self.state = "expired"
        self.waiting = False

    @property
    def pending(self) -> bool:
        return self.waiting

    def status(self) -> str:
        return self.state

    async def start(self) -> str:
        self.waiting = True
        return _LINK

    async def finish(self, code: str) -> str:
        self.codes.append(code)
        if code != "good-code":
            raise ClaudeLoginError(BAD_CODE_TEXT)
        self.state, self.waiting = "logged in until 2027-11-12 10:00 UTC", False
        return self.state


def _signed_in() -> tuple[TestClient, _FakeLogin]:
    app = create_app()
    fake = _FakeLogin()
    app.state.claude_login = fake
    client = TestClient(app)
    client.post("/api/auth/register", json={"username": "me", "password": "pw-123456"}, headers=ORIGIN)
    client.post("/api/auth/login", json={"username": "me", "password": "pw-123456"}, headers=ORIGIN)
    return client, fake


def test_status_says_whether_roost_is_logged_in():
    client, _ = _signed_in()
    assert client.get("/api/claude-login").json() == {"status": "expired", "logged_in": False, "pending": False}


def test_start_then_code_logs_in():
    client, fake = _signed_in()
    r = client.post("/api/claude-login/start", headers=ORIGIN)
    assert r.status_code == 200 and r.json() == {"url": _LINK}
    assert client.get("/api/claude-login").json()["pending"] is True

    r = client.post("/api/claude-login/code", json={"code": "  good-code \n"}, headers=ORIGIN)

    assert r.status_code == 200
    assert r.json() == {"status": "logged in until 2027-11-12 10:00 UTC", "logged_in": True, "pending": False}
    assert fake.codes == ["good-code"]


def test_a_wrong_code_is_a_plain_refusal_without_the_code():
    client, _ = _signed_in()
    client.post("/api/claude-login/start", headers=ORIGIN)
    r = client.post("/api/claude-login/code", json={"code": "wrong-code-123"}, headers=ORIGIN)
    assert r.status_code == 400 and r.json()["detail"] == BAD_CODE_TEXT
    assert "wrong-code-123" not in r.text


def test_a_code_that_cannot_be_one_never_reaches_the_cli():
    client, fake = _signed_in()
    for body in ({"code": "a b; rm"}, {"code": ""}, {"code": 5}, {}, {"code": "x", "more": 1}):
        r = client.post("/api/claude-login/code", json=body, headers=ORIGIN)
        assert r.status_code == 422 and "rm" not in r.text
    assert fake.codes == []


def test_every_route_needs_a_session():
    client = TestClient(create_app())
    assert client.get("/api/claude-login").status_code == 401
    assert client.post("/api/claude-login/start", headers=ORIGIN).status_code == 401
    assert client.post("/api/claude-login/code", json={"code": "good-code"}, headers=ORIGIN).status_code == 401


def test_changes_need_the_origin():
    client, fake = _signed_in()
    assert client.post("/api/claude-login/start", headers=BAD_O).status_code == 403
    assert client.post("/api/claude-login/code", json={"code": "good-code"}, headers=BAD_O).status_code == 403
    assert fake.codes == [] and not fake.waiting
