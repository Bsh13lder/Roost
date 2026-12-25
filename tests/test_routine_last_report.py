"""Owner, 2026-12-01 ("smooth like Grok"): Gela's "Urgent overdue tasks check" reported the same overdue task five
times a day, because a routine run never saw what it said last time. A run now gets its own last real report (the
newest reply in its run log that was not "[nothing new]"), quoted as data, and the rule to reply [nothing new] when
nothing that matters changed. It never makes a run tainted that wasn't: a report from a tainted run is shown only to
a routine whose runs start tainted anyway."""

from __future__ import annotations

import pytest

from roost.bots.models import Avatar, BotDraft
from roost.bots.store import BotStore
from roost.config import load_config
from roost.constants import ROUTINE_LAST_REPORT_MAX_CHARS
from roost.db.connection import init_db
from roost.gateway.auth import register_user
from roost.routines.last_report import last_report
from roost.talk.instructions import ROUTINE_LAST_REPORT_HEADING, routine_section
from roost.talk.store import TalkStore


@pytest.fixture
async def rig():
    config = load_config()
    await init_db(config)
    user = await register_user(config, "alice", "pw-123456")
    bot = await BotStore(config).create(user.id, BotDraft(name="Gela", job="j", instructions="",
                                                         avatar=Avatar("round", "#22c55e", "none")))
    talk = TalkStore(config)
    thread = await talk.create_thread(user.id, bot.id)
    return talk, user.id, thread.id


async def _run(talk, user_id, thread_id, reply: str, *, tainted: bool) -> None:
    await talk.add_message(user_id, thread_id, "user", "Run the routine", kind="routine")
    await talk.add_message(user_id, thread_id, "bot", reply, tainted=tainted)


async def test_the_newest_real_report_is_picked_and_nothing_new_is_skipped(rig):
    talk, user_id, thread_id = rig
    await _run(talk, user_id, thread_id, "Old news.", tainted=False)
    await _run(talk, user_id, thread_id, "The Vodafone box is overdue.", tainted=False)
    await _run(talk, user_id, thread_id, "[nothing new]", tainted=False)
    found = await last_report(talk, user_id, thread_id, routine_tainted=False)
    assert found == "The Vodafone box is overdue."


async def test_a_tainted_report_is_shown_only_to_a_routine_that_starts_tainted(rig):
    talk, user_id, thread_id = rig
    await _run(talk, user_id, thread_id, "Read from a web page.", tainted=True)
    assert await last_report(talk, user_id, thread_id, routine_tainted=False) == ""
    assert await last_report(talk, user_id, thread_id, routine_tainted=True) == "Read from a web page."


async def test_no_runs_yet_and_a_long_report_is_clipped(rig):
    talk, user_id, thread_id = rig
    assert await last_report(talk, user_id, thread_id, routine_tainted=False) == ""
    await _run(talk, user_id, thread_id, "x" * (ROUTINE_LAST_REPORT_MAX_CHARS + 500), tainted=False)
    found = await last_report(talk, user_id, thread_id, routine_tainted=False)
    assert len(found) <= ROUTINE_LAST_REPORT_MAX_CHARS


def test_the_section_quotes_it_as_data_and_says_when_to_stay_quiet():
    section = routine_section("Overdue check", "Planned 21:00, running now.",
                              last_report="The <b>Vodafone</b> box is overdue.")
    assert ROUTINE_LAST_REPORT_HEADING in section and "<b>" not in section
    assert "[nothing new]" in section.split(ROUTINE_LAST_REPORT_HEADING, 1)[1]
    assert ROUTINE_LAST_REPORT_HEADING not in routine_section("Overdue check", "Planned 21:00.")
