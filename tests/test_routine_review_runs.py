"""The routine reviewer end to end (smart reviewer, Task 5): a tainted routine fires on the scheduler, its bot (in
Auto-edit) changes the owner's records, and the gate's reviewer (the scripted worker: ``fits`` when the routine's
instructions name the record's noun) lets the change run or skips it and keeps it for the owner."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from roost.approvals.models import BotApproval
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.llm.types import TextDelta, ToolCallRequested, TurnDone
from roost.routine_review.guard import ROUTINE_SKIPPED_TEXT
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.store import RoutineReviewStore
from roost.routines.hooks import RoutineHooks
from roost.routines.launcher import RoutineLauncher
from roost.routines.models import RoutineDraft
from roost.routines.runs import RoutineRunStore
from roost.routines.schedule import parse_schedule
from roost.routines.scheduler import RoutineScheduler
from roost.routines.store import RoutineStore
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from roost.tasks.service import TaskService
from roost.tasks.store import TaskStore
from team_helpers import RecordingModel, make_bot, wait_idle

NOW = datetime(2026, 10, 21, 8, 0, tzinfo=timezone.utc)
SCHEDULE = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["10:07"]})
INSTRUCTIONS = "Each morning tidy my tasks: delete the ones that are done."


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


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


async def _fire(cfg, user_id: str, bot_id: str, call: ToolCallRequested):
    """Fire one tainted routine whose bot makes ``call`` and then replies; returns the tool results it read."""
    clock = FakeClock(NOW)
    events, talk, bots = EventHub(cfg), TalkStore(cfg), BotStore(cfg)
    model = RecordingModel(ScriptedTeamModel({"Tidy": [[call, TurnDone("tool_use")],
                                                       [TextDelta("Tidied."), TurnDone("end_turn")]]}))
    routines, runs, store = RoutineStore(cfg, talk, clock=clock), RoutineRunStore(cfg, clock=clock), RoutineReviewStore(cfg)
    hooks = RoutineHooks(talk, events, runs, routines, clock=clock,
                         review=RoutineReviewKit(StoreRoutineReads(routines, store), store))
    cards = ApprovalStore(cfg)
    runner = TurnRunner(cfg, bots, talk, events, DeskFactory(cfg), model, ActivityBoard(),
                        approvals=ApprovalWiring(cards, SessionOks()), routines=hooks)
    hooks.attach(runner, cards, bots)
    routine = await routines.create(user_id, RoutineDraft(bot_id=bot_id, name="Tidy", instructions=INSTRUCTIONS,
                                                          schedule=SCHEDULE, created_by="user", tainted=True))
    scheduler = RoutineScheduler(cfg, clock=clock, launcher=RoutineLauncher(talk, runner, runs, events), runs=runs,
                                 routines=routines, turns=runner, bots=bots, hooks=hooks)
    clock.now = NOW + timedelta(minutes=9)
    await scheduler.tick()
    await wait_idle(runner)
    results = [t.text for r in model.requests for t in r.turns if t.role == "tool"]
    return routine, store, results


async def _rig(cfg):
    user_id = (await register_user(cfg, "alice", "pw-123456")).id
    bot = await make_bot(cfg, user_id, "Tidy")
    await BotStore(cfg).set_approval(user_id, bot.id, BotApproval("auto_edit", frozenset()), auto_review=False)
    domain = build_domain_tools(cfg, EventHub(cfg))
    clean = RecordContext(user_id=user_id, bot_id=bot.id, tainted=False)
    await domain.run("add_task", {"title": "Old done task"}, clean)
    await domain.run("add_note", {"title": "Packing list", "content": "Socks"}, clean)
    return user_id, bot.id


async def _open_tasks(cfg, user_id: str) -> list[str]:
    return [t.title for t in await TaskService(TaskStore(cfg), EventHub(cfg)).list(user_id, status="open")]


async def test_a_change_the_instructions_ask_for_runs_audited_routine_review(cfg):
    user_id, bot_id = await _rig(cfg)
    call = ToolCallRequested(id="d1", name="delete_task", arguments={"task": "Old done task"})
    _, store, results = await _fire(cfg, user_id, bot_id, call)
    assert await _open_tasks(cfg, user_id) == []
    assert ("delete_task", "do", "routine_review") in _audit(cfg)
    assert results and ROUTINE_SKIPPED_TEXT not in results


async def test_a_change_beyond_them_is_skipped_kept_and_never_run(cfg):
    user_id, bot_id = await _rig(cfg)
    call = ToolCallRequested(id="d1", name="delete_note", arguments={"note": "Packing list"})
    routine, store, results = await _fire(cfg, user_id, bot_id, call)
    assert ROUTINE_SKIPPED_TEXT in results
    assert ("delete_note", "never", "routine_skipped") in _audit(cfg)
    [skip] = await store.open_skips(user_id)
    assert (skip.tool, skip.routine_id, skip.thread_id) == ("delete_note", routine.id, routine.thread_id)
    from roost.notes.service import NoteService
    from roost.notes.store import NoteStore
    notes = await NoteService(NoteStore(cfg), EventHub(cfg)).list(user_id)
    assert [n.title for n in notes] == ["Packing list"]
