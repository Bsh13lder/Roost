"""GoogleStore (Google mail and Drive, task 1): sealed app codes and accounts, one row per address."""

from __future__ import annotations

import sqlite3

import pytest

from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.gateway.auth import register_user
from roost.google.models import GoogleApp, GoogleRefused
from roost.google.store import GoogleStore

CLIENT_ID = "123456789-abcdefghij0123.apps.googleusercontent.com"
SECRET = "GOCSPX-super-secret-value"
SCOPES = ("openid", "email")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def user_id(cfg):
    return (await register_user(cfg, "alice", "pw-123456")).id


@pytest.fixture
async def other_id(cfg):
    return (await register_user(cfg, "bob", "pw-123456")).id


def _raw(cfg, sql, params=()):
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


async def _add(store, user_id, email="me@gmail.com", name="Me", token="rt-1", main="bot-main"):
    return await store.upsert_account(user_id, email=email, name=name, refresh_token=token, scopes=SCOPES,
                                      main_bot_id=main)


async def test_app_codes_are_sealed_and_come_back(cfg, user_id):
    store = GoogleStore(cfg)
    assert await store.get_app(user_id) is None
    await store.put_app(user_id, GoogleApp(CLIENT_ID, SECRET))
    raw = _raw(cfg, "SELECT client_id_sealed, client_secret_sealed FROM google_apps")[0]
    assert all(v.startswith("enc:v2") for v in raw) and SECRET not in raw[1]
    app = await store.get_app(user_id)
    assert app == GoogleApp(CLIENT_ID, SECRET) and SECRET not in repr(app)
    await store.put_app(user_id, GoogleApp(CLIENT_ID, "other"))
    assert (await store.get_app(user_id)).client_secret == "other"


async def test_one_row_per_google_address(cfg, user_id):
    store = GoogleStore(cfg)
    first = await _add(store, user_id, email="Me@Gmail.com", name="Home")
    second = await _add(store, user_id, email="me@gmail.com", name="Other", token="rt-2")
    assert first.id == second.id and len(await store.accounts(user_id)) == 1
    assert second.name == "Home" and second.state == "ok" and second.lasting is False
    assert await store.refresh_token_of(user_id, first.id) == "rt-2"
    raw = _raw(cfg, "SELECT email_sealed, refresh_token_sealed FROM google_accounts")[0]
    assert all(v.startswith("enc:v2") for v in raw)


async def test_a_new_account_is_on_for_the_main_bot_only(cfg, user_id):
    store = GoogleStore(cfg)
    account = await _add(store, user_id)
    assert account.bot_ids == ("bot-main",)
    assert [a.id for a in await store.for_bot(user_id, "bot-main")] == [account.id]
    assert await store.for_bot(user_id, "bot-other") == ()
    await store.set_bots(user_id, account.id, ("bot-other",))
    again = await _add(store, user_id, token="rt-3")
    assert again.bot_ids == ("bot-other",)


async def test_another_users_account_is_none_everywhere(cfg, user_id, other_id):
    store = GoogleStore(cfg)
    account = await _add(store, user_id)
    assert await store.account(other_id, account.id) is None
    assert await store.refresh_token_of(other_id, account.id) is None
    assert await store.rename(other_id, account.id, "X") is None
    assert await store.delete(other_id, account.id) is False
    assert await store.accounts(other_id) == () and await store.get_app(other_id) is None
    assert (await store.account(user_id, account.id)).name == "Me"


async def test_the_sixth_account_is_refused(cfg, user_id):
    store = GoogleStore(cfg)
    for n in range(5):
        await _add(store, user_id, email=f"a{n}@gmail.com")
    with pytest.raises(GoogleRefused, match="You can add up to 5 Google accounts."):
        await _add(store, user_id, email="a6@gmail.com")
    await _add(store, user_id, email="a0@gmail.com", token="again")


async def test_delete_removes_the_token(cfg, user_id):
    store = GoogleStore(cfg)
    account = await _add(store, user_id)
    assert await store.delete(user_id, account.id) is True
    assert await store.refresh_token_of(user_id, account.id) is None
    assert _raw(cfg, "SELECT count(*) FROM google_accounts")[0][0] == 0


async def test_rename_mark_and_name_limit(cfg, user_id):
    store = GoogleStore(cfg)
    account = await _add(store, user_id)
    renamed = await store.rename(user_id, account.id, "  Work  ")
    assert renamed.name == "Work"
    with pytest.raises(GoogleRefused):
        await store.rename(user_id, account.id, "x" * 31)
    with pytest.raises(GoogleRefused):
        await store.rename(user_id, account.id, "   ")
    marked = await store.mark(user_id, account.id, state="expired", lasting=True, expired_told_at="2026-12-18T00:00:00+00:00")
    assert (marked.state, marked.lasting, marked.expired_told_at) == ("expired", True, "2026-12-18T00:00:00+00:00")
    assert (await store.mark(user_id, account.id)).state == "expired"
    assert await store.mark(user_id, "nope", state="ok") is None
