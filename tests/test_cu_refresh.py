"""Owner, 2026-12-25 ("it gets stuck much more often"): a refused act cost three model steps (refused, "Look first",
a look) before the bot could try again. A miss and a "Look first" now carry the page as it is, numbered, so the next act
runs at once. Nothing is clicked by the refusal itself."""

from __future__ import annotations

import pytest

from roost.computer_use.refusal_keys import refusal_key
from roost.computer_use.runner_refresh import REFRESHED_TEXT
from roost.computer_use.session import LOOK_FIRST_TEXT, TAKEN_TEXT
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskAsleep

from cu_run_helpers import make_cu_rig, step


@pytest.fixture
async def rig():
    config = load_config()
    await init_db(config)
    return await make_cu_rig(config)


async def test_a_miss_shows_the_page_so_the_next_act_runs(rig):
    cu = rig.computer()
    await step(cu, "look")
    missed = await step(cu, "click", target={"text": "Nowhere"}, expect="x")
    assert refusal_key(missed.text) == "miss" and REFRESHED_TEXT in missed.text and "[2]" in missed.text
    assert missed.looked and rig.desk.inputs == ()
    await step(cu, "click", index=2, expect="the jobs list shows")
    assert rig.page.state_name == "jobs"


async def test_an_act_with_no_look_shows_the_page_so_the_next_act_runs(rig):
    cu = rig.computer()
    refused = await step(cu, "click", target={"text": "Jobs"}, expect="jobs")
    assert refused.text.startswith(LOOK_FIRST_TEXT) and REFRESHED_TEXT in refused.text
    assert refusal_key(refused.text) == "look_first" and rig.desk.inputs == ()
    await step(cu, "click", index=2, expect="jobs")
    assert rig.page.state_name == "jobs"


async def test_a_point_miss_names_the_number_of_the_page_it_shows(rig):
    cu = rig.computer()
    await step(cu, "look")
    missed = await step(cu, "click", x=455, y=160, expect="x")
    assert refusal_key(missed.text) == "miss_point" and REFRESHED_TEXT in missed.text
    assert "Nearest control in your newest look: [" in missed.text


async def test_the_fourth_miss_still_ends_in_a_stuck_card(rig):
    cu = rig.computer()
    await step(cu, "look")
    done = [await step(cu, "click", target={"text": "Nowhere"}, expect="x") for _ in range(4)]
    assert [outcome.block is not None for outcome in done] == [False, False, False, True]


async def test_after_you_had_the_computer_the_bot_still_looks_itself(rig):
    cu = rig.computer()
    await step(cu, "look")
    rig.control.take(rig.bot.id)
    rig.control.give_back(rig.bot.id)
    assert (await step(cu, "click", index=2, expect="jobs")).text == TAKEN_TEXT


async def test_while_you_hold_the_computer_a_refusal_shows_nothing(rig):
    cu = rig.computer()
    rig.control.take(rig.bot.id)
    assert (await step(cu, "click", index=2, expect="jobs")).text == LOOK_FIRST_TEXT


async def test_a_sleeping_computer_keeps_the_short_sentence(rig, monkeypatch):
    async def asleep():
        raise DeskAsleep("asleep")

    monkeypatch.setattr(rig.desk, "front_window", asleep)
    cu = rig.computer()
    assert (await step(cu, "click", index=2, expect="jobs")).text == LOOK_FIRST_TEXT
