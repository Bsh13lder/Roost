"""The spend limit (buy on your word, Task 2): schema v56, ``SpendLimitStore`` and ``/api/purchases/limit``."""

from __future__ import annotations

import sqlite3

import httpx
import pytest

from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import latest_version
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.migrate.lazyclaw.constants import SUPPORTED_SCHEMA_VERSIONS
from roost.purchases.constants import SPEND_LIMIT_DEFAULT, SPEND_LIMIT_MAX
from roost.purchases.limit_store import SpendLimitStore

O = {"Origin": "http://127.0.0.1:18800"}
LIMIT = "/api/purchases/limit"


async def _login(app, username: str) -> httpx.AsyncClient:
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test")
    await client.post("/api/auth/login", json={"username": username, "password": "pw-123456"}, headers=O)
    return client


@pytest.fixture
async def rig(tmp_path):
    cfg = load_config()
    await init_db(cfg)
    app = create_app()
    alice_user = await register_user(cfg, "alice", "pw-123456")
    bob_user = await register_user(cfg, "bob", "pw-123456")
    alice, bob = await _login(app, "alice"), await _login(app, "bob")
    yield cfg, alice, bob, alice_user.id, bob_user.id
    await alice.aclose()
    await bob.aclose()


def test_schema_is_v56():
    assert latest_version() >= 56
    assert 56 in SUPPORTED_SCHEMA_VERSIONS


async def test_migration_adds_the_table_and_the_card_column(rig):
    cfg = rig[0]
    con = sqlite3.connect(get_db_path(cfg))
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == latest_version()
        assert [r[1] for r in con.execute("PRAGMA table_info(spend_settings)")] == [
            "user_id", "limit_amount", "updated_at"]
        cards = {r[1]: r[2] for r in con.execute("PRAGMA table_info(approval_cards)")}
        assert cards["purchase_up_to"] == "REAL"
    finally:
        con.close()


async def test_default_limit_is_50(rig):
    cfg, alice, _, alice_id, _ = rig
    assert SPEND_LIMIT_DEFAULT == 50.0
    assert await SpendLimitStore(cfg).get(alice_id) == 50.0
    got = await alice.get(LIMIT)
    assert got.status_code == 200 and got.json() == {"limit": 50.0}


async def test_set_and_get_round_trip(rig):
    cfg, alice, _, alice_id, _ = rig
    store = SpendLimitStore(cfg)
    assert await store.set(alice_id, 120.5) == 120.5
    assert await store.get(alice_id) == 120.5
    put = await alice.put(LIMIT, json={"limit": 20}, headers=O)
    assert put.status_code == 200 and put.json() == {"limit": 20.0}
    assert (await alice.get(LIMIT)).json() == {"limit": 20.0}
    assert await store.get(alice_id) == 20.0
    zero = await alice.put(LIMIT, json={"limit": 0}, headers=O)        # 0 means always ask
    assert zero.status_code == 200 and (await alice.get(LIMIT)).json() == {"limit": 0.0}
    top = await alice.put(LIMIT, json={"limit": SPEND_LIMIT_MAX}, headers=O)
    assert top.status_code == 200 and top.json() == {"limit": float(SPEND_LIMIT_MAX)}


async def test_limit_is_per_user(rig):
    cfg, alice, bob, alice_id, bob_id = rig
    assert (await alice.put(LIMIT, json={"limit": 75}, headers=O)).status_code == 200
    assert (await bob.get(LIMIT)).json() == {"limit": 50.0}
    store = SpendLimitStore(cfg)
    assert (await store.get(alice_id), await store.get(bob_id)) == (75.0, 50.0)
    await store.set(bob_id, 5.0)
    assert (await alice.get(LIMIT)).json() == {"limit": 75.0}


async def test_put_rejects_negative_and_huge(rig):
    _, alice, _, _, _ = rig
    for body in ({"limit": -1}, {"limit": -0.01}, {"limit": SPEND_LIMIT_MAX + 1}, {"limit": 1e12},
                 {"limit": "20"}, {"limit": True}, {"limit": None}, {}, {"limit": 20, "extra": 1}):
        assert (await alice.put(LIMIT, json=body, headers=O)).status_code == 422, body
    for raw in (b'{"limit": NaN}', b'{"limit": Infinity}', b'{"limit": 1e999}'):
        bad = await alice.put(LIMIT, content=raw, headers={**O, "Content-Type": "application/json"})
        assert bad.status_code == 422, raw
    assert (await alice.get(LIMIT)).json() == {"limit": 50.0}


async def test_store_refuses_an_amount_outside_the_range(rig):
    cfg, _, _, alice_id, _ = rig
    store = SpendLimitStore(cfg)
    for amount in (-1.0, SPEND_LIMIT_MAX + 1.0, float("nan"), float("inf"), "20", True):
        with pytest.raises(ValueError):
            await store.set(alice_id, amount)
    assert await store.get(alice_id) == 50.0


async def test_needs_a_session_and_an_origin(rig):
    _, alice, _, _, _ = rig
    async with httpx.AsyncClient(transport=alice._transport, base_url="http://roost.test") as anon:
        assert (await anon.get(LIMIT)).status_code == 401
        assert (await anon.put(LIMIT, json={"limit": 1}, headers=O)).status_code == 401
    assert (await alice.put(LIMIT, json={"limit": 1})).status_code == 403
    assert (await alice.get(LIMIT)).json() == {"limit": 50.0}
