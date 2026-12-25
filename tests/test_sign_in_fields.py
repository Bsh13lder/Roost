"""Owner, 2026-12-01 ("I want to save the password, it needs to show the fields in the chat like Grok"): a bot that
asks you to sign in (``request_sign_in``) on the page in front, when that page shows a password or code box, stops on
the same Sign-in card with the masked field (and Save in Vault) that ``ask_secret_field`` gives, whichever of the
two tools it picked. Another site, or a page with no such box, keeps the plain card."""

from __future__ import annotations

import pytest

from roost.computer_use.saved_login import NOT_FILLED_TEXT
from roost.computer_use.vault_login import NO_LOGIN_TEXT
from roost.config import load_config
from roost.db.connection import init_db
from roost.signin import secret_tool
from roost.talk.instructions import SIGN_IN_PAGE_NOTE

from cu_run_helpers import make_cu_rig, run_step


@pytest.fixture
async def rig():
    config = load_config()
    await init_db(config)
    return await make_cu_rig(config)


async def test_a_password_box_in_front_turns_the_sign_in_card_into_a_field_card(rig):
    runner = rig.tool_runner()
    await run_step(runner, "look", picture=False)
    said = await run_step(runner, "request_sign_in", site="shop.example", why="to see your orders")
    block = runner.block
    assert block is not None and block.sign_in and block.field == "password"
    assert block.host == "shop.example" and block.note == "to see your orders"
    assert said == secret_tool.ASKED_TEXT.format(kind="password", host="shop.example")


async def test_a_page_with_no_box_keeps_the_plain_sign_in_card(rig):
    rig.page.state_name = "jobs"
    runner = rig.tool_runner()
    await run_step(runner, "look", picture=False)
    await run_step(runner, "request_sign_in", site="shop.example", why="a passkey")
    assert runner.block is not None and runner.block.sign_in and runner.block.field == ""


async def test_another_site_keeps_the_plain_sign_in_card(rig):
    runner = rig.tool_runner()
    await run_step(runner, "request_sign_in", site="https://shop.example.org/", why="orders")
    assert runner.block is None or runner.block.field == ""


def test_kind_is_password_for_a_password_box_and_code_otherwise():
    from types import SimpleNamespace as T
    password = T(secret_field=True, card_field=False, input_type="password")
    code = T(secret_field=True, card_field=False, input_type="text")
    card = T(secret_field=True, card_field=True, input_type="text")
    assert secret_tool.secret_kind([code, password]) == "password"
    assert secret_tool.secret_kind([code]) == "code"
    assert secret_tool.secret_kind([card]) is None and secret_tool.secret_kind([]) is None


def test_no_saved_login_points_the_bot_at_the_field_card():
    for text in (NO_LOGIN_TEXT, NOT_FILLED_TEXT, SIGN_IN_PAGE_NOTE):
        assert "ask_secret_field" in text


def test_several_ways_in_are_asked_once_with_an_options_card():
    # Owner, 2026-12-01: Sign in with Google or another way, like Grok.
    assert "ask_choice" in SIGN_IN_PAGE_NOTE and "Continue with Google, Apple, Microsoft" in SIGN_IN_PAGE_NOTE
    assert "pick the user's account" in SIGN_IN_PAGE_NOTE and "check your phone" in SIGN_IN_PAGE_NOTE
