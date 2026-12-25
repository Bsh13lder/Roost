"""The skip streak (smart reviewer 2, R3.2): three skipped changes in a row end a routine's run, and its Report
says so first. A change that really ran between skips starts the count again; reads leave it as it was."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from roost.approvals.models import BotApproval
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.llm.types import TextDelta, ToolCallRequested, TurnDone
from roost.routine_review.constants import ROUTINE_SKIP_STREAK_MAX
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.store import RoutineReviewStore
from roost.routine_review.streak import SkipStreak
from roost.routines.hooks import RoutineHooks
from roost.routines.launcher import RoutineLauncher
from roost.routines.models import ReportBody, RoutineDraft
from roost.routines.runs import RoutineRunStore
from roost.routines.schedule import parse_schedule
from roost.routines.scheduler import RoutineScheduler
from roost.routines.store import RoutineStore
from roost.routines.texts import SKIP_STREAK_TEXT
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from team_helpers import RecordingModel, make_bot, wait_idle

NOW = datetime(2026, 10, 21, 8, 0, tzinfo=timezone.utc)
SCHEDULE = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["10:07"]})
INSTRUCTIONS = "Each morning tidy my tasks: delete the ones that are done."
NOTES = ("Packing list", "Recipes", "Gift ideas", "Books")
REPLY = "Tidied."


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def test_skip_streak_after_is_pure():
    start = SkipStreak()
    one = start.after(skipped=True, ran=False)
    assert (start.count, one.count) == (0, 1)
    assert one.after(skipped=False, ran=False) == one                 # a read leaves it as it was
    assert one.after(skipped=False, ran=True) == SkipStreak()          # a change that ran starts it again
    streak = start
    for _ in range(ROUTINE_SKIP_STREAK_MAX):
        assert not streak.ended
        streak = streak.after(skipped=True, ran=False)
    assert streak.ended and streak.count == ROUTINE_SKIP_STREAK_MAX


async def _rig(cfg):
    user_id = (await register_user(cfg, "alice", "pw-123456")).id
    bot = await make_bot(cfg, user_id, "Tidy")
    await BotStore(cfg).set_approval(user_id, bot.id, BotApproval("auto_edit", frozenset()), auto_review=False)
    domain = build_domain_tools(cfg, EventHub(cfg))
    clean = RecordContext(user_id=user_id, bot_id=bot.id, tainted=False)
    for title in NOTES:
        await domain.run("add_note", {"title": title, "content": "x"}, clean)
    return user_id, bot.id


def _delete(n: int) -> list:
    """One step: the bot deletes a note (beyond a task-tidying routine: skipped)."""
    return [ToolCallRequested(id=f"d{n}", name="delete_note", arguments={"note": NOTES[n]}), TurnDone("tool_use")]


ADD_TASK = [ToolCallRequested(id="a1", name="add_task", arguments={"title": "Water the plants"}), TurnDone("tool_use")]
LIST_TASKS = [ToolCallRequested(id="l1", name="list_tasks", arguments={}), TurnDone("tool_use")]
END = [TextDelta(REPLY), TurnDone("end_turn")]


async def _fire(cfg, user_id: str, bot_id: str, script: list[list]):
    """Fire one tainted routine whose bot follows ``script``; returns the Reports, the model and the skip store."""
    clock = FakeClock(NOW)
    events, talk, bots = EventHub(cfg), TalkStore(cfg), BotStore(cfg)
    model = RecordingModel(ScriptedTeamModel({"Tidy": script}))
    routines, runs, store = RoutineStore(cfg, talk, clock=clock), RoutineRunStore(cfg, clock=clock), RoutineReviewStore(cfg)
    hooks = RoutineHooks(talk, events, runs, routines, clock=clock,
                         review=RoutineReviewKit(StoreRoutineReads(routines, store), store))
    cards = ApprovalStore(cfg)
    runner = TurnRunner(cfg, bots, talk, events, DeskFactory(cfg), model, ActivityBoard(),
                        approvals=ApprovalWiring(cards, SessionOks()), routines=hooks)
    hooks.attach(runner, cards, bots)
    await routines.create(user_id, RoutineDraft(bot_id=bot_id, name="Tidy", instructions=INSTRUCTIONS,
                                                schedule=SCHEDULE, created_by="user", tainted=True))
    scheduler = RoutineScheduler(cfg, clock=clock, launcher=RoutineLauncher(talk, runner, runs, events), runs=runs,
                                 routines=routines, turns=runner, bots=bots, hooks=hooks)
    clock.now = NOW + timedelta(minutes=9)
    await scheduler.tick()
    await wait_idle(runner)
    thread, _ = await talk.ensure_main_thread(user_id, bot_id)
    messages = await talk.list_messages(user_id, thread.id)
    return [ReportBody(**json.loads(m.body)) for m in messages if m.kind == "report"], model, store


async def test_three_skips_in_a_row_end_the_run_with_the_streak_report(cfg):
    user_id, bot_id = await _rig(cfg)
    script = [_delete(0), LIST_TASKS, _delete(1), _delete(2), _delete(3), END]
    reports, model, store = await _fire(cfg, user_id, bot_id, script)
    assert len(model.requests) == 4               # the run ended right after the third skip: no fourth delete, no reply
    skips = await store.open_skips(user_id)
    assert len(skips) == ROUTINE_SKIP_STREAK_MAX
    [report] = reports
    assert report.text.startswith(SKIP_STREAK_TEXT)
    assert sorted(report.skip_ids) == sorted(s.id for s in skips)


async def test_a_call_that_ran_resets_the_streak(cfg):
    user_id, bot_id = await _rig(cfg)
    script = [_delete(0), _delete(1), ADD_TASK, _delete(2), _delete(3), END]
    reports, model, store = await _fire(cfg, user_id, bot_id, script)
    assert len(model.requests) == len(script)     # the run went on to its reply
    assert len(await store.open_skips(user_id)) == 4
    [report] = reports
    assert report.text.startswith(REPLY) and SKIP_STREAK_TEXT not in report.text
