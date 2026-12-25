"""Schema v51/v52 skips (``review_skips`` since v52) and ``routine_allowances`` and their sealed store (smart reviewer,
Task 4; steps 3–6, Task 2)."""

from __future__ import annotations

import sqlite3

import pytest

from roost.approvals.models import ArgRow, CardState, PendingCall
from roost.computer_use.models import ActResolution, resolution_to_json
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import MIGRATIONS, latest_version
from roost.gateway.auth import register_user
from roost.migrate.lazyclaw.constants import SUPPORTED_SCHEMA_VERSIONS
from roost.routine_review.models import SkipOut, skip_as_card, skip_out
from roost.routine_review.store import RoutineReviewStore
from roost.routine_review.words import ALLOWANCE_PREFIX, act_allowance_words, allowance_words
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.talk.store import TalkStore
from team_helpers import make_bot

SECRET = "Quarterly plan with a secret word: zebra"


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def _rig(cfg, name="alice"):
    user = await register_user(cfg, name, "pw-123456")
    bot = await make_bot(cfg, user.id, "Helper")
    routine = await RoutineStore(cfg, TalkStore(cfg)).create(user.id, RoutineDraft(
        bot_id=bot.id, name="Tidy", instructions="Tidy my tasks.",
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    return user, bot, routine


def _step(tool="delete_task") -> PendingCall:
    return PendingCall(tool=tool, arguments={"task_id": "t1", "note": SECRET}, topic=None, title="Delete a task",
                       rows=(ArgRow("note", "Note", SECRET),))


async def _skip(store, user, bot, routine, run_id="run1"):
    return await store.add_skip(user.id, bot_id=bot.id, routine_id=routine.id, run_id=run_id,
                                thread_id=routine.thread_id, step=_step())


def test_migration_51_creates_both_tables_and_latest_version_is_51(cfg):
    versions = [m.version for m in MIGRATIONS]
    assert versions.count(51) == 1 and versions == sorted(versions) and latest_version() >= 51
    assert 51 in SUPPORTED_SCHEMA_VERSIONS
    con = sqlite3.connect(get_db_path(cfg))
    try:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"routine_skips", "routine_allowances"} <= names
        assert con.execute("PRAGMA user_version").fetchone()[0] == latest_version()
    finally:
        con.close()


async def test_a_skip_round_trips_its_pending_call_sealed(cfg):
    user, bot, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    skip = await _skip(store, user, bot, routine)
    assert skip.state == "open" and skip.closed_at is None and skip.tool == "delete_task"
    got = await store.get_skip(user.id, skip.id)
    assert got is not None and got.step.tool == "delete_task" and got.step.arguments["note"] == SECRET
    con = sqlite3.connect(get_db_path(cfg))
    try:
        raw = con.execute("SELECT steps FROM review_skips WHERE id = ?", (skip.id,)).fetchone()[0]
    finally:
        con.close()
    assert raw.startswith("enc:v2") and "zebra" not in raw
    assert [s.id for s in await store.open_skips(user.id)] == [skip.id]
    assert [s.id for s in await store.skips_for_run(user.id, "run1")] == [skip.id]
    assert await store.count_for_run(user.id, "run1") == 1 and await store.count_for_run(user.id, "other") == 0


async def test_another_users_skip_is_none_and_close_is_a_no_op(cfg):
    user, bot, routine = await _rig(cfg)
    other = await register_user(cfg, "bob", "pw-123456")
    store = RoutineReviewStore(cfg)
    skip = await _skip(store, user, bot, routine)
    assert await store.get_skip(other.id, skip.id) is None
    assert await store.close_skip(other.id, skip.id, "done") is None
    assert await store.open_skips(other.id) == () and await store.skips_for_run(other.id, "run1") == ()
    assert (await store.get_skip(user.id, skip.id)).state == "open"


async def test_close_wins_once(cfg):
    user, bot, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    skip = await _skip(store, user, bot, routine)
    closed = await store.close_skip(user.id, skip.id, "done")
    assert closed is not None and closed.state == "done" and closed.closed_at is not None
    assert await store.close_skip(user.id, skip.id, "dismissed") is None
    assert (await store.get_skip(user.id, skip.id)).state == "done"
    assert await store.open_skips(user.id) == ()


async def test_an_allowance_replaces_a_live_one_for_the_same_tool_and_words_are_roosts(cfg):
    user, bot, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    first = await store.add_allowance(user.id, routine.id, "delete_task")
    assert first.words == ALLOWANCE_PREFIX + "delete a task" == allowance_words("delete_task")
    assert first.words == "Allowed by you: delete a task"
    second = await store.add_allowance(user.id, routine.id, "delete_task")
    await store.add_allowance(user.id, routine.id, "add_step")
    live = await store.live_allowances(user.id, routine.id)
    assert {a.tool for a in live} == {"delete_task", "add_step"} and len(live) == 2
    assert second.id in {a.id for a in live} and first.id not in {a.id for a in live}
    assert await store.revoke_allowance(user.id, routine.id, second.id) is True
    assert await store.revoke_allowance(user.id, routine.id, second.id) is False
    assert {a.tool for a in await store.live_allowances(user.id, routine.id)} == {"add_step"}


async def test_skip_as_card_carries_the_stored_step(cfg):
    user, bot, routine = await _rig(cfg)
    skip = await _skip(RoutineReviewStore(cfg), user, bot, routine)
    card = skip_as_card(skip)
    assert card.kind == "ask" and card.state is CardState.OPEN and card.tainted is True
    assert card.steps == (skip.step,) and card.bot_id == bot.id and card.id == skip.id
    out = skip_out(skip)
    assert isinstance(out, SkipOut) and out.title == "Delete a task" and out.rows[0].value == SECRET


def _act_step(host="www.upwork.com") -> PendingCall:
    act = ActResolution(tool="click", url=f"https://{host}/messages", host=host, target=None, point=(10, 10),
                        covered_by="", nav_host="", commit="send")
    return PendingCall(tool="click", arguments={"index": 3}, topic=None, title="Send message",
                       act=resolution_to_json(act))


def _set_created(cfg, skip_id: str, created_at: str) -> None:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        con.execute("UPDATE review_skips SET created_at = ? WHERE id = ?", (created_at, skip_id))
        con.commit()
    finally:
        con.close()


async def test_a_chain_skip_has_no_routine_and_its_source(cfg):
    user, bot, _routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    skip = await store.add_skip(user.id, bot_id=bot.id, routine_id=None, run_id="run9", thread_id="handoff-thread",
                                step=_step(), source="handoff", chat_thread_id="chat-thread")
    got = await store.get_skip(user.id, skip.id)
    assert got is not None and got.routine_id is None and got.source == "handoff"
    assert got.chat_thread_id == "chat-thread" and got.act_host is None and got.step == _step()
    out = skip_out(got)
    assert out.routine_id is None and out.source == "handoff" and out.chat_thread_id == "chat-thread"
    assert out.may_allow is False
    assert await store.skips_for_run(user.id, "run9") == (got,)


async def test_a_routine_skip_may_be_allowed(cfg):
    user, bot, routine = await _rig(cfg)
    out = skip_out(await _skip(RoutineReviewStore(cfg), user, bot, routine))
    assert out.source == "routine" and out.may_allow is True and out.chat_thread_id is None


async def test_an_act_skip_keeps_its_host(cfg):
    user, bot, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    skip = await store.add_skip(user.id, bot_id=bot.id, routine_id=routine.id, run_id="run1",
                                thread_id=routine.thread_id, step=_act_step())
    got = await store.get_skip(user.id, skip.id)
    assert got is not None and got.act_host == "upwork.com" and got.tool == "click"   # its site, as an allowance names it
    assert got.step.act == _act_step().act
    plain = await _skip(store, user, bot, routine)
    assert plain.act_host is None


async def test_count_today_counts_one_routines_skips_since_local_midnight(cfg):
    user, bot, routine = await _rig(cfg)
    other = await RoutineStore(cfg, TalkStore(cfg)).create(user.id, RoutineDraft(
        bot_id=bot.id, name="Other", instructions="Other job.",
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["11:00"]}), created_by="user"))
    store = RoutineReviewStore(cfg)
    old = await _skip(store, user, bot, routine)
    _set_created(cfg, old.id, "2026-11-24T22:59:00+00:00")       # before Madrid's midnight of the 25th
    await _skip(store, user, bot, routine)
    await _skip(store, user, bot, routine)
    await _skip(store, user, bot, other)
    await store.add_skip(user.id, bot_id=bot.id, routine_id=None, run_id="r", thread_id="t", step=_step(),
                         source="room")
    since = "2026-11-24T23:00:00+00:00"
    assert await store.count_today(user.id, routine.id, since_utc=since) == 2
    assert await store.count_today(user.id, other.id, since_utc=since) == 1
    other_user = await register_user(cfg, "bob", "pw-123456")
    assert await store.count_today(other_user.id, routine.id, since_utc=since) == 0


async def test_an_act_allowance_is_per_action_and_host_and_words_are_roosts(cfg):
    user, _bot, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    first = await store.add_allowance(user.id, routine.id, "act:send", host="upwork.com")
    assert first.words == "Allowed by you: send on upwork.com" == act_allowance_words("send", "upwork.com")
    assert first.host == "upwork.com" and first.tool == "act:send"
    elsewhere = await store.add_allowance(user.id, routine.id, "act:send", host="example.com")
    again = await store.add_allowance(user.id, routine.id, "act:send", host="upwork.com")
    submit = await store.add_allowance(user.id, routine.id, "act:submit", host="upwork.com")
    record = await store.add_allowance(user.id, routine.id, "delete_task")
    assert submit.words == "Allowed by you: submit a form on upwork.com" and record.host is None
    live = {a.id: (a.tool, a.host) for a in await store.live_allowances(user.id, routine.id)}
    assert live == {elsewhere.id: ("act:send", "example.com"), again.id: ("act:send", "upwork.com"),
                    submit.id: ("act:submit", "upwork.com"), record.id: ("delete_task", None)}
    with pytest.raises(ValueError):
        await store.add_allowance(user.id, routine.id, "act:pay", host="upwork.com")
    with pytest.raises(ValueError):
        await store.add_allowance(user.id, routine.id, "act:send")


async def test_open_skips_are_newest_first(cfg):
    user, bot, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    first = await _skip(store, user, bot, routine)
    second = await _skip(store, user, bot, routine)
    _set_created(cfg, first.id, "2026-11-25T08:00:00+00:00")
    _set_created(cfg, second.id, "2026-11-25T09:00:00+00:00")
    assert [s.id for s in await store.open_skips(user.id)] == [second.id, first.id]
    assert [s.id for s in await store.open_skips(user.id, routine_id=routine.id)] == [second.id, first.id]


async def test_another_users_skip_or_allowance_is_none(cfg):
    user, bot, routine = await _rig(cfg)
    other = await register_user(cfg, "bob", "pw-123456")
    store = RoutineReviewStore(cfg)
    skip = await store.add_skip(user.id, bot_id=bot.id, routine_id=None, run_id="r", thread_id="t", step=_step(),
                                source="handoff")
    allowance = await store.add_allowance(user.id, routine.id, "act:send", host="upwork.com")
    assert await store.get_skip(other.id, skip.id) is None and await store.open_skips(other.id) == ()
    assert await store.live_allowances(other.id, routine.id) == ()
    assert await store.revoke_allowance(other.id, routine.id, allowance.id) is False
    with pytest.raises(LookupError):
        await store.add_allowance(other.id, routine.id, "act:send", host="upwork.com")
