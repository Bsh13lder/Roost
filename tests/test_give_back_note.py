"""The Give it back note: your own words, optional, up to GIVE_BACK_NOTE_MAX_CHARS, never saved in Vault."""

from __future__ import annotations

import pytest

from roost.config import load_config
from roost.constants import GIVE_BACK_NOTE_MAX_CHARS
from roost.db.connection import db_session, init_db
from roost.desk.stuck import Block, host_of_url
from roost.stuck.models import CardDraft, CardState
from roost.stuck.store import StuckStore
from roost.talk.store import TalkStore
from test_vault_routes import O, REQUEST, _chat_lines, _setup, _signed_in


async def _items(cfg, user_id: str) -> list[tuple[str, int]]:
    async with db_session(cfg) as db:
        rows = await (await db.execute(
            "SELECT kind, tainted FROM work_items WHERE user_id = ? ORDER BY created_at", (user_id,))).fetchall()
    return [(r[0], r[1]) for r in rows]


async def _open_card(cfg, user_id, bot, thread, tainted=False):
    url = "https://shop.example/kettle"
    return await StuckStore(cfg).open(user_id, CardDraft(
        bot_id=bot.id, thread_id=thread.id, work_item_id=None, request=REQUEST, tainted=tainted,
        block=Block(reason="login", url=url, host=host_of_url(url), note="")))


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def test_the_cap_is_4000():
    assert GIVE_BACK_NOTE_MAX_CHARS == 4000


async def test_give_back_note_is_posted_as_your_own_message_and_never_saved(cfg):
    app, user, bot = await _setup(cfg)
    app.state.control.take(bot.id)
    async with _signed_in(app) as c:
        r = await c.request("DELETE", f"/api/bots/{bot.id}/control", json={"note": "  The code was 123, retry.  "}, headers=O)
    assert r.status_code == 200 and app.state.control.held(bot.id) is None
    assert await app.state.vault_store.list_for_bot(user.id, bot.id) == ()
    assert await _chat_lines(app, user.id, bot.id) == ["The code was 123, retry."]


async def test_give_back_note_rides_with_the_account_line(cfg):
    app, user, bot = await _setup(cfg)
    app.state.control.take(bot.id)
    async with _signed_in(app) as c:
        r = await c.request("DELETE", f"/api/bots/{bot.id}/control",
                            json={"account": "work", "note": "Use the blue one"}, headers=O)
    assert r.status_code == 200
    assert await _chat_lines(app, user.id, bot.id) == ["I signed in on github.com as work.\n\nMy note: Use the blue one"]


async def test_a_blank_note_says_nothing_and_a_long_one_is_a_422(cfg):
    app, user, bot = await _setup(cfg)
    app.state.control.take(bot.id)
    async with _signed_in(app) as c:
        ok = await c.request("DELETE", f"/api/bots/{bot.id}/control", json={"note": "   "}, headers=O)
        app.state.control.take(bot.id)
        long = await c.request("DELETE", f"/api/bots/{bot.id}/control",
                               json={"note": "x" * (GIVE_BACK_NOTE_MAX_CHARS + 1)}, headers=O)
    assert (ok.status_code, long.status_code) == (200, 422)
    assert "4000" in long.text
    assert await _chat_lines(app, user.id, bot.id) == []


async def test_clearing_a_stuck_card_with_a_note_adds_it_to_the_continue_line(cfg):
    app, user, bot = await _setup(cfg, on=None)
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    url = "https://shop.example/kettle"
    card = await StuckStore(cfg).open(user.id, CardDraft(
        bot_id=bot.id, thread_id=thread.id, work_item_id=None, request=REQUEST, tainted=False,
        block=Block(reason="login", url=url, host=host_of_url(url), note="")))
    async with _signed_in(app) as c:
        r = await c.post(f"/api/stuck/{card.id}/clear", json={"note": "Pick the cheap one"}, headers=O)
    assert r.status_code == 200
    [line] = [m for m in await app.state.talk.list_messages(user.id, thread.id) if m.kind == "card_answer"]
    assert line.body.endswith("\n\nMy note: Pick the cheap one")
    assert await app.state.vault_store.list_for_bot(user.id, bot.id) == ()


async def test_a_plain_note_queues_one_untainted_message_item(cfg):
    app, user, bot = await _setup(cfg)
    app.state.control.take(bot.id)
    async with _signed_in(app) as c:
        await c.request("DELETE", f"/api/bots/{bot.id}/control", json={"note": "Try again"}, headers=O)
    assert await _items(cfg, user.id) == [("message", 0)]


async def test_a_plain_note_answers_the_bots_open_stuck_card_like_typing_in_the_chat(cfg):
    app, user, bot = await _setup(cfg)
    thread, _ = await app.state.talk.ensure_main_thread(user.id, bot.id)
    card = await _open_card(cfg, user.id, bot, thread)
    app.state.control.take(bot.id)
    async with _signed_in(app) as c:
        r = await c.request("DELETE", f"/api/bots/{bot.id}/control", json={"note": "It is fixed now"}, headers=O)
    assert r.status_code == 200
    assert (await StuckStore(cfg).get(user.id, card.id)).state is CardState.REPLIED
    assert await _items(cfg, user.id) == [("message", 0)]                    # one run, not two


async def test_a_tainted_card_with_a_note_gives_a_tainted_item(cfg):
    app, user, bot = await _setup(cfg, on=None)
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    card = await _open_card(cfg, user.id, bot, thread, tainted=True)
    async with _signed_in(app) as c:
        r = await c.post(f"/api/stuck/{card.id}/clear", json={"note": "Go on"}, headers=O)
    assert r.status_code == 200
    assert await _items(cfg, user.id) == [("card_answer", 1)]


async def test_a_failed_post_says_what_to_do_and_leaves_control_given_back(cfg):
    app, user, bot = await _setup(cfg)
    app.state.control.take(bot.id)

    async def boom(*_a, **_k):
        raise RuntimeError("queue down")

    app.state.vault.tell_note = boom
    async with _signed_in(app) as c:
        r = await c.request("DELETE", f"/api/bots/{bot.id}/control", json={"note": "secret words"}, headers=O)
    assert r.status_code == 502 and "send it in the chat" in r.json()["detail"]
    assert "secret words" not in r.text
    assert app.state.control.held(bot.id) is None
