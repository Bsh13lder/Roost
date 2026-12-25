"""Owner, 2026-12-01 ("it should show the fields the sign-in shows", after Gela's Wizz Air card asked only for a
password it could not use): a Sign-in card for a page whose form has one email or user-name box beside the password
box also shows that box (``name_field``: ``email`` or ``username``). Your name goes into the page's own box before
the password, read back, and Save in Vault keeps the two together. Neither value is logged, stored outside Vault,
put in a message, an event or an audit row; the audit keeps lengths only."""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import asynccontextmanager

import httpx
import pytest

from roost.bots.models import BotPatch
from roost.config import load_config
from roost.crypto.encryption import decrypt, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import MIGRATIONS
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.desk.stuck import Block
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.signin import secret_texts, secret_tool
from roost.stuck.models import CardDraft, CardState, stuck_card_out
from roost.stuck.store import StuckStore
from roost.vault.passwords import VaultPasswordStore

from team_helpers import make_bot, wait_idle

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
PASSWORD = "pw-123456"
SECRET = "Tr0ub4dor&3-horse"
EMAIL = "owner@example.org"

_EMAIL_BOX = fake_target("field", "Email", 100, 100, width=300, tag="input", input_type="email", sign_in_box=True)
_USER_BOX = fake_target("field", "Customer ID", 100, 100, width=300, tag="input", input_type="text",
                        sign_in_box=True)
_PASSWORD_BOX = fake_target("field", "Password", 100, 200, width=300, tag="input", input_type="password",
                            secret_field=True)
_SIGN_IN = fake_target("button", "Sign in", 100, 300, tag="button")
LOGIN = script([
    ("login", FakeScreenState(url="https://shop.example/en-gb", title="Shop", text="Sign in",
                              targets=(_EMAIL_BOX, _PASSWORD_BOX, _SIGN_IN))),
    ("id_login", FakeScreenState(url="https://shop.example/en-gb", title="Shop", text="Sign in",
                                 targets=(_USER_BOX, _PASSWORD_BOX, _SIGN_IN))),
    ("two_names", FakeScreenState(url="https://shop.example/en-gb", title="Shop", text="Sign in",
                                  targets=(_EMAIL_BOX, _USER_BOX, _PASSWORD_BOX, _SIGN_IN))),
    ("password_only", FakeScreenState(url="https://shop.example/en-gb", title="Shop", text="Sign in",
                                      targets=(_PASSWORD_BOX, _SIGN_IN))),
    ("chats", FakeScreenState(url="https://chats.example/", title="Chats", text="Your chats")),
])


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


# -- which name box the page shows ------------------------------------------------------------------------------------

def test_the_name_kind_is_email_or_username_for_one_box_and_none_otherwise():
    assert secret_tool.name_kind([_EMAIL_BOX, _PASSWORD_BOX]) == "email"
    assert secret_tool.name_kind([_USER_BOX, _PASSWORD_BOX]) == "username"
    assert secret_tool.name_kind([_EMAIL_BOX, _USER_BOX, _PASSWORD_BOX]) is None       # two: never guess which
    assert secret_tool.name_kind([_PASSWORD_BOX]) is None
    labelled = fake_target("field", "E-mail address", 1, 1, tag="input", input_type="text", sign_in_box=True)
    assert secret_tool.name_kind([labelled]) == "email"


async def _page(cfg, state: str):
    from cu_run_helpers import make_cu_rig
    rig = await make_cu_rig(cfg, screen=LOGIN)
    rig.page.state_name = state
    return rig.page


@pytest.mark.parametrize("state, name", [("login", "email"), ("id_login", "username"), ("two_names", ""),
                                         ("password_only", "")])
async def test_the_password_card_carries_the_pages_name_box(cfg, state, name):
    page = await _page(cfg, state)
    plain = Block(reason="login", url="https://shop.example/en-gb", host="shop.example", sign_in=True)
    upgraded = await secret_tool.field_upgrade(plain, page)
    assert upgraded.field == "password" and upgraded.name_field == name
    asked = await secret_tool.secret_field_block({"kind": "password", "site": "shop.example", "why": "orders"},
                                                 cards=True, page=page)
    assert isinstance(asked, Block) and asked.name_field == name


async def test_a_code_card_never_asks_for_a_name(cfg):
    page = await _page(cfg, "login")
    asked = await secret_tool.secret_field_block({"kind": "code", "site": "shop.example", "why": "the text"},
                                                 cards=True, page=page)
    assert isinstance(asked, Block) and asked.field == "code" and asked.name_field == ""


# -- the card keeps it -------------------------------------------------------------------------------------------------

def test_the_migration_adds_the_name_field_column():
    migration = next(m for m in MIGRATIONS if m.name == "sign-in name field")
    assert any(getattr(step, "column", "") == "name_field" for step in migration.steps)


async def _app(cfg, *, name_field: str = "email", field: str = "password", state: str = "login",
               user: str = "alice"):
    app = create_app()
    owner = await register_user(cfg, user, PASSWORD)
    bot = await make_bot(cfg, owner.id, "Gela")
    bot = await app.state.bots.update(owner.id, bot.id, BotPatch(computer="linux"))
    desk = app.state.desks.for_bot(bot.id, "linux")
    await desk.start_browser()
    desk.serve_screen(LOGIN)
    desk.page().state_name = state
    thread = await app.state.talk.create_thread(owner.id, bot.id)
    card = await StuckStore(cfg).open(owner.id, CardDraft(
        bot_id=bot.id, thread_id=thread.id, work_item_id=None, request="sign in", tainted=True, sign_in=True,
        block=Block(reason="login", url="https://shop.example/en-gb", host="shop.example", sign_in=True,
                    field=field, name_field=name_field)))
    return app, owner, bot, thread, card


@asynccontextmanager
async def _client(app, username: str = "alice"):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test") as client:
        assert (await client.post("/api/auth/login", json={"username": username, "password": PASSWORD},
                                  headers=ORIGIN)).status_code == 200
        try:
            yield client
        finally:
            await wait_idle(app.state.turns, timeout=8)


async def test_the_card_stores_and_shows_its_name_field(cfg):
    _, owner, _, _, card = await _app(cfg)
    assert card.name_field == "email"
    again = await StuckStore(cfg).get(owner.id, card.id)
    assert again.name_field == "email" and stuck_card_out(again).name_field == "email"


async def test_a_name_field_is_kept_only_on_a_password_card(cfg):
    _, owner, _, _, card = await _app(cfg, field="code")
    assert card.name_field is None
    assert (await StuckStore(cfg).get(owner.id, card.id)).name_field is None


# -- typing it -------------------------------------------------------------------------------------------------------

def _audit_rows(cfg) -> list[tuple]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT user_id, action, decision, detail FROM audit ORDER BY rowid").fetchall()
    finally:
        con.close()


async def test_your_email_then_your_password_go_into_the_pages_boxes_and_nowhere_else(cfg, caplog):
    caplog.set_level(logging.DEBUG)
    app, owner, bot, thread, card = await _app(cfg)
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": EMAIL},
                              headers=ORIGIN)
    assert r.status_code == 200 and r.json()["state"] == "cleared"
    assert SECRET not in r.text and EMAIL not in r.text
    desk = app.state.desks.for_bot(bot.id, "linux")
    page = desk.page()
    assert desk.typed_lengths == (len(EMAIL), len(SECRET))
    assert await page.box_text(_EMAIL_BOX.node_id) == EMAIL
    assert await page.box_text(_PASSWORD_BOX.node_id) == SECRET
    messages = await app.state.talk.list_messages(owner.id, thread.id)
    assert all(SECRET not in m.body and EMAIL not in m.body for m in messages)
    assert SECRET not in caplog.text and EMAIL not in caplog.text
    dek = await get_user_dek(cfg, owner.id)
    rows = [row for row in _audit_rows(cfg) if row[1] == "secret_typed"]
    detail = json.loads(decrypt(rows[0][3], dek, user_aad(owner.id, "audit:detail")))
    assert detail == {"kind": "password", "length": len(SECRET), "name_length": len(EMAIL)}
    con = sqlite3.connect(get_db_path(cfg))
    try:
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            for row in con.execute(f"SELECT * FROM {table}").fetchall():
                text = " ".join(str(v) for v in row)
                assert SECRET not in text and EMAIL not in text, table
    finally:
        con.close()


async def test_an_empty_name_leaves_the_pages_box_as_it_is(cfg):
    app, _, bot, _, card = await _app(cfg)
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": ""}, headers=ORIGIN)
    assert r.status_code == 200
    assert app.state.desks.for_bot(bot.id, "linux").typed_lengths == (len(SECRET),)


async def test_save_in_vault_keeps_the_name_with_the_password(cfg):
    app, owner, _, _, card = await _app(cfg)
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": EMAIL, "save": True},
                              headers=ORIGIN)
        assert r.status_code == 200
        listed = (await client.get("/api/vault/passwords")).json()
    assert [(row["host"], row["username"]) for row in listed] == [("shop.example", EMAIL)]
    assert (await VaultPasswordStore(cfg).secret(owner.id, listed[0]["id"])).password == SECRET


async def test_a_name_for_a_card_with_no_name_box_or_too_long_is_refused(cfg):
    app, _, bot, _, card = await _app(cfg, name_field="")
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": EMAIL}, headers=ORIGIN)
        assert r.status_code == 400 and r.json()["detail"] == secret_texts.NO_NAME_FIELD_DETAIL
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": "x" * 400},
                              headers=ORIGIN)
        assert r.status_code == 422 and "x" * 20 not in r.text
    assert app.state.desks.for_bot(bot.id, "linux").typed_lengths == ()


async def test_a_page_whose_name_box_is_gone_types_nothing_and_keeps_the_card(cfg):
    app, owner, bot, _, card = await _app(cfg)
    app.state.desks.for_bot(bot.id, "linux").page().state_name = "password_only"
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": EMAIL}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"] == secret_texts.NO_NAME_BOX_DETAIL
    assert app.state.desks.for_bot(bot.id, "linux").typed_lengths == ()
    assert (await StuckStore(cfg).get(owner.id, card.id)).state is CardState.OPEN


def test_the_cards_line_names_both_fields():
    assert secret_texts.secret_line("wizzair.com", "password", name_field="email").startswith(
        "Type your wizzair.com email and password here.")
    assert secret_texts.secret_line("bank.example", "password", name_field="username").startswith(
        "Type your bank.example user name and password here.")
    assert secret_texts.secret_line("wizzair.com", "password").startswith("Type your wizzair.com password here.")


async def test_the_cards_chat_body_carries_its_name_field(cfg):
    from roost.stuck.texts import stuck_message_body
    _, _, _, _, card = await _app(cfg)
    body = json.loads(stuck_message_body(card))
    assert body["name_field"] == "email" and body["line"].startswith("Type your shop.example email and password")


def test_a_name_box_in_another_sites_frame_is_never_offered():
    framed = fake_target("field", "Email", 1, 1, tag="input", input_type="email", sign_in_box=True,
                         cross_origin_frame=True)
    assert secret_tool.name_kind([framed, _PASSWORD_BOX]) is None


async def test_a_name_with_a_line_break_or_control_character_is_refused(cfg):
    # review, 2026-12-01: a newline would be typed as Enter and could send the form before the password is in
    app, _, bot, _, card = await _app(cfg)
    async with _client(app) as client:
        for name in ("me@example.org\n", "me\t@example.org", "me\x00"):
            r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": name},
                                  headers=ORIGIN)
            assert r.status_code == 422 and "example" not in r.text
    assert app.state.desks.for_bot(bot.id, "linux").typed_lengths == ()


async def test_a_page_that_cannot_be_read_keeps_the_card_without_a_name_box(cfg, monkeypatch):
    page = await _page(cfg, "login")
    original = page.targets
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("page went away")
        return await original()

    monkeypatch.setattr(page, "targets", flaky)
    asked = await secret_tool.secret_field_block({"kind": "password", "site": "shop.example", "why": "orders"},
                                                 cards=True, page=page)
    assert isinstance(asked, Block) and asked.field == "password" and asked.name_field == ""



# -- the card's own tab (owner, 2026-12-01: a routine brought WhatsApp to the front while the Wizz Air card waited) --

def _sign_in_in_another_tab(app, bot, monkeypatch) -> list[str]:
    """The bot's front tab shows chats.example; the card's site waits in tab WIZZ. Switching to it shows the form."""
    desk = app.state.desks.for_bot(bot.id, "linux")
    desk.page().state_name = "chats"
    desk.fake_tabs.add("WIZZ", "https://shop.example/en-gb", "Shop")
    switched: list[str] = []
    original = desk.switch_tab

    async def switch_tab(target_id: str) -> None:
        await original(target_id)
        switched.append(target_id)
        desk.page().state_name = "login"

    monkeypatch.setattr(desk, "switch_tab", switch_tab)
    return switched


async def test_your_answer_brings_the_cards_site_back_to_the_front_first(cfg, monkeypatch):
    app, _, bot, _, card = await _app(cfg)
    switched = _sign_in_in_another_tab(app, bot, monkeypatch)
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": EMAIL}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["state"] == "cleared"
    assert switched == ["WIZZ"]
    assert app.state.desks.for_bot(bot.id, "linux").typed_lengths == (len(EMAIL), len(SECRET))


async def test_with_no_tab_on_the_cards_site_nothing_is_typed(cfg):
    app, owner, bot, _, card = await _app(cfg)
    app.state.desks.for_bot(bot.id, "linux").page().state_name = "chats"
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"] == secret_texts.WRONG_PAGE_DETAIL.format(host="shop.example")
    assert app.state.desks.for_bot(bot.id, "linux").typed_lengths == ()
    assert (await StuckStore(cfg).get(owner.id, card.id)).state is CardState.OPEN


async def test_with_the_cards_tab_gone_its_page_opens_in_a_new_tab_and_your_answer_is_typed(cfg, monkeypatch):
    # owner, 2026-12-02: a page watch had loaded WhatsApp over the Wizz Air sign-in page; the phone said
    # "Already answered." Your answer now reopens the card's own page in a tab of its own, never over another tab.
    app, _, bot, _, card = await _app(cfg)
    desk = app.state.desks.for_bot(bot.id, "linux")
    desk.page().state_name = "chats"
    made: list[str] = []
    new_tab, open_page = desk.new_tab, desk.open_page

    async def record_new_tab() -> str:
        made.append(await new_tab())
        return made[-1]

    async def load(url: str):
        shown = await open_page(url)
        desk.page().state_name = "login"
        return shown

    monkeypatch.setattr(desk, "new_tab", record_new_tab)
    monkeypatch.setattr(desk, "open_page", load)
    async with _client(app) as client:
        r = await client.post(f"/api/stuck/{card.id}/secret", json={"value": SECRET, "name": EMAIL}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["state"] == "cleared"
    assert len(made) == 1 and desk.open_page_calls[-1] == "https://shop.example/en-gb"
    assert desk.typed_lengths == (len(EMAIL), len(SECRET))
