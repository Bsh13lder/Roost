"""Offline expenses (docs/plans/2026-11-08-roost-offline-tasks.md, Offline 2): an expense line the phone kept while
it couldn't reach Roost is read as of the moment it was typed, never guessed, and made once per client id."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.money.expense_store import ExpenseClientIdTaken, ExpenseStore
from roost.money.models import ExpenseDraft
from roost.money.project_store import ProjectStore
from tz_helpers import MADRID_TZ

ORIGIN = {"Origin": "http://127.0.0.1:18800"}


def _client() -> TestClient:
    c = TestClient(create_app())
    assert c.post("/api/auth/register", json={"username": "alice", "password": "pw-123456"}, headers=ORIGIN).status_code == 201
    return c


def _offline(c: TestClient, text: str, typed_at: datetime, client_id: str | None = None) -> httpx.Response:
    body = {"client_id": client_id or str(uuid4()), "text": text, "typed_at": typed_at.isoformat()}
    return c.post("/api/money/offline", json=body, headers=ORIGIN)


def _hours_ago(hours: int) -> datetime:
    return datetime.now(MADRID_TZ) - timedelta(hours=hours)


def _range(c: TestClient, days: int = 10) -> list[dict]:
    today = datetime.now(MADRID_TZ).date()
    first = (today - timedelta(days=days)).isoformat()
    return c.get(f"/api/money/range?from={first}&to={today.isoformat()}").json()["expenses"]


def test_a_line_is_read_as_of_the_moment_it_was_typed():
    c = _client()
    typed = _hours_ago(50)
    made = _offline(c, "€12,50 lunch yesterday vendor:Bar *", typed)
    assert made.status_code == 201, made.text
    row = made.json()
    assert (row["amount"], row["currency"], row["description"], row["vendor"]) == ("12.50", "EUR", "lunch", "Bar")
    assert row["spent_at"] == (typed.date() - timedelta(days=1)).isoformat()
    assert row["is_favorite"] is True and row["created"] is True and row["kind"] == "expense"


def test_a_line_with_no_day_is_the_day_it_was_typed():
    c = _client()
    typed = _hours_ago(30)
    row = _offline(c, "8 coffee", typed).json()
    assert row["spent_at"] == typed.date().isoformat() and row["amount"] == "8.00"


def test_money_in_is_kept_apart():
    c = _client()
    row = _offline(c, "+€100 refund", _hours_ago(1)).json()
    assert row["kind"] == "income"


def test_the_same_client_id_makes_one_expense():
    c = _client()
    client_id = str(uuid4())
    first = _offline(c, "€5 bread", _hours_ago(1), client_id)
    again = _offline(c, "€5 bread", _hours_ago(1), client_id)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"] and again.json()["created"] is False
    assert [e["description"] for e in _range(c)] == ["bread"]


def test_a_deleted_expense_is_not_made_again_by_a_repeated_sync():
    c = _client()
    client_id = str(uuid4())
    made = _offline(c, "€5 bread", _hours_ago(1), client_id).json()
    assert c.delete(f"/api/money/expenses/{made['id']}", headers=ORIGIN).status_code in (200, 204)
    again = _offline(c, "€5 bread", _hours_ago(1), client_id)
    assert again.status_code == 200 and again.json()["created"] is False
    assert _range(c) == []


def test_an_unknown_project_stays_in_the_note_and_files_under_general():
    c = _client()
    row = _offline(c, "€9 taxi /Nowhere", _hours_ago(1)).json()
    assert "/Nowhere" in row["description"]
    assert row["project"] == "General"


def test_a_known_project_is_used():
    c = _client()
    project = c.post("/api/projects", json={"name": "Trip"}, headers=ORIGIN)
    assert project.status_code == 201, project.text
    row = _offline(c, "€30 hotel /Trip", _hours_ago(1)).json()
    assert row["project"] == "Trip" and row["description"] == "hotel"


def test_a_day_after_the_typed_moment_stays_in_the_note():
    c = _client()
    typed = _hours_ago(1)
    row = _offline(c, "€3 tip tomorrow", typed).json()
    assert row["spent_at"] == typed.date().isoformat()
    assert "tomorrow" in row["description"]


def test_a_repeat_on_money_in_stays_in_the_note():
    c = _client()
    row = _offline(c, "+€50 pocket money monthly", _hours_ago(1)).json()
    assert row["kind"] == "income" and "monthly" in row["description"]


def test_a_line_with_no_amount_is_refused():
    c = _client()
    refused = _offline(c, "lunch with Ana", _hours_ago(1))
    assert refused.status_code == 422
    assert _range(c) == []


def test_a_note_too_long_is_refused():
    c = _client()
    assert _offline(c, "€3 " + "x" * 250, _hours_ago(1)).status_code == 422


def test_bad_bodies_are_refused():
    c = _client()
    now = datetime.now(MADRID_TZ)
    assert _offline(c, "", now).status_code == 422
    assert _offline(c, "   ", now).status_code == 422
    assert _offline(c, "€1 x", now, client_id="not-a-uuid").status_code == 422
    assert _offline(c, "€1 x", now + timedelta(days=2)).status_code == 422
    assert _offline(c, "€1 x", now - timedelta(days=400)).status_code == 422
    body = {"client_id": str(uuid4()), "text": "€1 x", "typed_at": now.isoformat(), "extra": 1}
    assert c.post("/api/money/offline", json=body, headers=ORIGIN).status_code == 422
    naive = {"client_id": str(uuid4()), "text": "€1 x", "typed_at": "2026-11-08T10:00:00"}
    assert c.post("/api/money/offline", json=naive, headers=ORIGIN).status_code == 422


def test_it_needs_the_origin_header():
    c = _client()
    body = {"client_id": str(uuid4()), "text": "€1 x", "typed_at": datetime.now(MADRID_TZ).isoformat()}
    assert c.post("/api/money/offline", json=body).status_code == 403


async def test_client_ids_are_per_user():
    app = create_app()
    cfg = load_config()
    await init_db(cfg)
    for name in ("alice", "bob"):
        await register_user(cfg, name, "pw-123456")
    transport = httpx.ASGITransport(app=app)
    body = {"client_id": str(uuid4()), "text": "€2 mine", "typed_at": datetime.now(MADRID_TZ).isoformat()}
    async with httpx.AsyncClient(transport=transport, base_url="http://roost.test") as alice, \
            httpx.AsyncClient(transport=transport, base_url="http://roost.test") as bob:
        for client, name in ((alice, "alice"), (bob, "bob")):
            await client.post("/api/auth/login", json={"username": name, "password": "pw-123456"}, headers=ORIGIN)
        theirs = await alice.post("/api/money/offline", json=body, headers=ORIGIN)
        mine = await bob.post("/api/money/offline", json=body, headers=ORIGIN)
        assert (theirs.status_code, mine.status_code) == (201, 201)
        assert theirs.json()["id"] != mine.json()["id"]


async def test_a_client_id_already_taken_writes_nothing():
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    project = await ProjectStore(cfg).find_or_create(user.id, "General", created_by_bot=None, tainted=False)
    store = ExpenseStore(cfg)
    draft = ExpenseDraft(project_id=project.id, amount=Decimal("4"), spent_at="2026-11-10")
    client_id = str(uuid4())
    first = await store.add(user.id, draft, created_by_bot=None, tainted=False, client_id=client_id)
    with pytest.raises(ExpenseClientIdTaken):
        await store.add(user.id, draft, created_by_bot=None, tainted=False, client_id=client_id)
    assert (await store.find_by_client_id(user.id, client_id)).id == first.id
    assert len(await store.list_range(user.id, "2026-11-01", "2026-12-01")) == 1
