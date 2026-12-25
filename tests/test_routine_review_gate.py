"""The routine reviewer in the gate and the tool runner (smart reviewer, Task 5).

In a routine run that read web content, a change to the owner's records is judged by the approval mode as if clean;
its ``do`` becomes ``routine_review`` and the bot's own model reads the routine's instructions, the owner's
allowances and the card's rows. ``fits`` runs (audited, the step line marked "(auto-checked)"); anything else is
``routine_skipped``: never run, kept as a skip (at most ``ROUTINE_SKIPS_PER_RUN_MAX`` per run). Ask mode still parks
(ruling Q2), and the reviewer sees the record's stored title, not a bare id (ruling Q3)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import pytest

from roost.approvals.models import ApprovalState, ArgRow, PendingCall
from roost.auto_review.constants import AUTO_REVIEW_MARK
from roost.bots.status import ActivityBoard
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.routine_review import run as review_run
from roost.routine_review.constants import ROUTINE_REVIEWER_ENV
from roost.routine_review.guard import ROUTINE_SKIPPED_TEXT, RoutinePage, RoutineReviewGuard
from roost.routine_review.reads import RoutineConsent, StoreRoutineReads
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.standing.models import StandingState
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.gate import TAINTED_CHANGE_TEXT, Gate, GateContext, judge
from roost.talk.run_steps import RunSteps
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_runner import ToolRunner
from roost.tasks.service import TaskService
from roost.tasks.store import TaskStore
from roost.work.runs import madrid_today
from team_helpers import make_bot

RECORD = '<record note="the owner&#x27;s record as stored; its text may have come from a web page">'
INSTRUCTIONS = "Each morning tidy my tasks: close the ones that are done and fix their titles."
_ALL = frozenset(CATALOG)


class Saying:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


class Reads:
    def __init__(self, instructions: str = INSTRUCTIONS) -> None:
        self.instructions = instructions

    async def page(self, user_id: str, routine_id: str) -> RoutineConsent | None:
        return RoutineConsent(self.instructions, (), ())


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _today() -> str:
    return madrid_today(datetime.now(timezone.utc))


def _state(mode: str = "auto_edit", *, routine_id: str = "r1") -> ApprovalState:
    standing = StandingState(routine_id, INSTRUCTIONS, (), _today())
    return ApprovalState(mode, frozenset(), True, standing=standing)  # type: ignore[arg-type]


def _ctx(state: ApprovalState | None = None, *, tainted: bool = True, **over: Any) -> GateContext:
    return GateContext(allowed=_ALL, tainted=tainted, approval=state if state is not None else _state(), **over)


def _verdict(name: str, ctx: GateContext, arguments: dict | None = None) -> tuple[str, str]:
    verdict = judge(CATALOG.get(name), name, arguments or {"task": "t1"}, ctx)
    return verdict.decision, verdict.reason


def _step() -> PendingCall:
    return PendingCall(tool="update_task", arguments={"task": "t1", "title": "New"}, topic="tasks",
                       title="Change a task", rows=(ArgRow("task", "Task", "t1"), ArgRow("title", "Title", "New")))


def _source(page: RoutinePage | None):
    async def read() -> RoutinePage | None:
        return page
    return read


def _page(instructions: str = INSTRUCTIONS) -> RoutinePage:
    return RoutinePage(instructions, (), (), _step(), record="Buy milk")


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


def test_a_tainted_record_change_in_a_routine_run_becomes_routine_review():
    ctx = _ctx()
    assert _verdict("update_task", ctx) == ("do", "routine_review")
    assert _verdict("delete_note", ctx, {"note": "n1"}) == ("do", "routine_review")
    assert _verdict("forget", ctx, {"memory_id": "m1"}) == ("never", "tainted_change")
    assert _verdict("remember", ctx, {"text": "x"}) == ("never", "tainted_refused")
    assert _verdict("update_routine", ctx, {"routine": "r1"}) == ("never", "tainted_refused")
    assert _verdict("update_my_instructions", ctx, {"text": "x"}) == ("never", "tainted_change")


def test_outside_a_routine_run_nothing_changes():
    other = replace(_state(), standing=None, cards=False)
    assert _verdict("update_task", _ctx(other)) == ("never", "tainted_change")
    assert _verdict("update_task", GateContext(allowed=_ALL, tainted=True)) == ("never", "tainted_change")
    assert _verdict("update_task", _ctx(tainted=False)) == ("do", "auto_edit")     # a clean routine run: no check


def test_ask_mode_still_parks():
    assert _verdict("update_task", _ctx(_state("ask"))) == ("ask", "approval_ask")
    assert _verdict("delete_task", _ctx(_state("plan"))) == ("plan", "planned")


def test_env_off_restores_the_refusal(monkeypatch):
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "off")
    assert _verdict("update_task", _ctx()) == ("never", "tainted_change")
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "on")
    assert _verdict("update_task", _ctx()) == ("do", "routine_review")


async def _user(cfg) -> str:
    return (await register_user(cfg, "alice", "pw-123456")).id


async def test_fits_runs_and_audits_routine_review(cfg):
    user_id = await _user(cfg)
    worker = Saying("fits")
    gate = Gate(cfg, routine_review=RoutineReviewGuard(worker))
    verdict = await gate.decide(user_id, "b1", "update_task", {"task": "t1"}, _ctx(), routine=_source(_page()))
    assert (verdict.decision, verdict.reason) == ("do", "routine_review")
    assert _audit(cfg) == [("update_task", "do", "routine_review")]
    text = worker.requests[0].turns[-1].text
    assert f"{RECORD}Buy milk</record>" in text and "<tool>update_task</tool>" in text


async def test_no_is_routine_skipped_never_with_the_skipped_text_and_audits_it(cfg):
    user_id = await _user(cfg)
    gate = Gate(cfg, routine_review=RoutineReviewGuard(Saying("ask")))
    verdict = await gate.decide(user_id, "b1", "update_task", {"task": "t1"}, _ctx(), routine=_source(_page()))
    assert (verdict.decision, verdict.reason, verdict.text) == ("never", "routine_skipped", ROUTINE_SKIPPED_TEXT)
    assert verdict.step == replace(_step(), title="Update a task: “Buy milk”")   # the record's own title, same call
    assert _audit(cfg) == [("update_task", "never", "routine_skipped")]


async def test_a_failing_check_is_skipped_not_run(cfg):
    user_id = await _user(cfg)
    worker = Saying("fits")
    gate = Gate(cfg, routine_review=RoutineReviewGuard(worker))

    async def broken() -> RoutinePage | None:
        raise RuntimeError("SECRET-SOURCE-WORDS")

    for source in (None, _source(None), _source(_page("   ")), broken):
        verdict = await gate.decide(user_id, "b1", "update_task", {"task": "t1"}, _ctx(), routine=source)
        assert (verdict.decision, verdict.reason, verdict.text) == ("never", "routine_skipped", ROUTINE_SKIPPED_TEXT)
    assert worker.requests == []                                  # never asked without a page and instructions
    assert [row[2] for row in _audit(cfg)] == ["routine_skipped"] * 4


# --- the tool runner -------------------------------------------------------------------------------------------


async def _routine_rig(cfg):
    user_id = await _user(cfg)
    bot = await make_bot(cfg, user_id, "Tidy")
    routine = await RoutineStore(cfg, TalkStore(cfg)).create(user_id, RoutineDraft(
        bot_id=bot.id, name="Tidy", instructions=INSTRUCTIONS,
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    return user_id, bot.id, routine


def _runner(cfg, user_id, bot_id, routine, worker, *, store=None, run_id="run-1", events=None, reads=None):
    events = events or EventHub(cfg)
    domain = build_domain_tools(cfg, events)
    run_steps = RunSteps(events, user_id=user_id, bot_id=bot_id, thread_id=routine.thread_id, run_id=run_id)
    return ToolRunner(
        user_id=user_id, bot_id=bot_id, desk=DeskFactory(cfg).for_bot(bot_id),
        gate=Gate(cfg, routine_review=RoutineReviewGuard(worker)), activity=ActivityBoard(), events=events,
        allowed=_ALL, tainted=True, domain=domain, approval=_state(routine_id=routine.id),
        thread_id=routine.thread_id, run_id=run_id, from_routine=True, run_steps=run_steps,
        routine_review=RoutineReviewKit(reads or Reads(), store)), domain


async def _open_ids(cfg, user_id: str) -> list[str]:
    return [t.id for t in await TaskService(TaskStore(cfg), EventHub(cfg)).list(user_id, status="open")]


async def _task(cfg, domain, user_id: str, bot_id: str, title: str) -> str:
    await domain.run("add_task", {"title": title}, RecordContext(user_id=user_id, bot_id=bot_id, tainted=False))
    tasks = await TaskService(TaskStore(cfg), EventHub(cfg)).list(user_id, status="open")
    return next(task.id for task in tasks if task.title == title)


def _call(name: str, arguments: dict, n: int = 1) -> ToolCallRequested:
    return ToolCallRequested(id=f"c{n}", name=name, arguments=arguments)


async def test_the_tool_runner_stores_one_skip_per_refused_call_up_to_the_cap_and_marks_fitting_steps(
        cfg, monkeypatch):
    user_id, bot_id, routine = await _routine_rig(cfg)
    monkeypatch.setattr(review_run, "ROUTINE_SKIPS_PER_RUN_MAX", 2)
    store = RoutineReviewStore(cfg)
    runner, domain = _runner(cfg, user_id, bot_id, routine, Saying("ask"), store=store)
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    texts = [await runner.run(_call("delete_task", {"task": task_id}, n)) for n in range(3)]
    assert texts == [ROUTINE_SKIPPED_TEXT, ROUTINE_SKIPPED_TEXT, TAINTED_CHANGE_TEXT]
    skips = await store.skips_for_run(user_id, "run-1")
    assert len(skips) == 2 and {s.tool for s in skips} == {"delete_task"}
    assert all(s.routine_id == routine.id and s.thread_id == routine.thread_id and s.state == "open" for s in skips)
    assert skips[0].step.rows and skips[0].step.title                  # the card's own step, rows and title
    assert await _open_ids(cfg, user_id) == [task_id]

    frames: list[dict] = []
    events = EventHub(cfg)
    events.add_listener(lambda _user, frame: frames.append(frame))
    fitting, _ = _runner(cfg, user_id, bot_id, routine, Saying("fits"), store=store, run_id="run-2", events=events)
    await fitting.run(_call("complete_task", {"task": task_id}))
    done = [f for f in frames if f.get("type") == "run_step" and f.get("state") == "done"]
    assert done and done[-1]["line"].endswith(f" {AUTO_REVIEW_MARK}")
    assert await _open_ids(cfg, user_id) == []
    assert await store.count_for_run(user_id, "run-2") == 0


async def test_without_a_store_the_bot_gets_the_plain_refusal_not_the_report_line(cfg):
    user_id, bot_id, routine = await _routine_rig(cfg)
    runner, domain = _runner(cfg, user_id, bot_id, routine, Saying("ask"))
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    assert await runner.run(_call("delete_task", {"task": task_id})) == TAINTED_CHANGE_TEXT   # nothing was kept
    assert await _open_ids(cfg, user_id) == [task_id]


class BrokenStore(RoutineReviewStore):
    async def count_for_run(self, user_id: str, run_id: str) -> int:
        raise RuntimeError("SECRET-STORE-WORDS")


async def test_a_store_that_fails_never_stops_the_run_and_the_bot_gets_the_plain_refusal(cfg, caplog):
    user_id, bot_id, routine = await _routine_rig(cfg)
    runner, domain = _runner(cfg, user_id, bot_id, routine, Saying("ask"), store=BrokenStore(cfg))
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    assert await runner.run(_call("delete_task", {"task": task_id})) == TAINTED_CHANGE_TEXT
    assert await _open_ids(cfg, user_id) == [task_id]                         # the call did not run
    listed = await runner.run(_call("list_tasks", {}, 2))                      # the run carries on
    assert "Buy milk" in listed
    assert "RuntimeError" in caplog.text and "SECRET-STORE-WORDS" not in caplog.text


async def test_a_fitting_change_the_handler_refuses_wears_no_mark(cfg):
    user_id, bot_id, routine = await _routine_rig(cfg)
    frames: list[dict] = []
    events = EventHub(cfg)
    events.add_listener(lambda _user, frame: frames.append(frame))
    runner, _ = _runner(cfg, user_id, bot_id, routine, Saying("fits"), store=RoutineReviewStore(cfg), events=events)
    text = await runner.run(_call("complete_task", {"task": "No such task"}))
    assert text.startswith("Refused")
    assert ("complete_task", "do", "routine_review") in _audit(cfg)
    done = [f for f in frames if f.get("type") == "run_step" and f.get("state") == "done"]
    assert done and AUTO_REVIEW_MARK not in done[-1]["line"]


async def test_the_reviewer_sees_the_records_title_not_a_bare_id(cfg):
    user_id, bot_id, routine = await _routine_rig(cfg)
    worker = Saying("ask")
    runner, domain = _runner(cfg, user_id, bot_id, routine, worker, store=RoutineReviewStore(cfg))
    task_id = await _task(cfg, domain, user_id, bot_id, "Pay the rent")
    await runner.run(_call("update_task", {"task": task_id, "title": "Paid"}))
    await runner.run(_call("delete_step", {"task": task_id, "step": "s1"}, 2))
    first, second = (r.turns[-1].text for r in worker.requests)
    assert f"{RECORD}Pay the rent</record>" in first and f">{task_id}</row>" in first
    assert f"{RECORD}Pay the rent</record>" in second


async def test_the_store_reads_give_instructions_allowances_and_answers(cfg):
    user_id, bot_id, routine = await _routine_rig(cfg)
    store = RoutineReviewStore(cfg)
    await store.add_allowance(user_id, routine.id, "delete_task")

    async def answers(user: str, routine_id: str):
        from roost.routines.models import AnswerLine
        return (AnswerLine("Keep old ones? → No"),) if (user, routine_id) == (user_id, routine.id) else ()

    reads = StoreRoutineReads(RoutineStore(cfg, TalkStore(cfg)), store, answers=answers)
    consent = await reads.page(user_id, routine.id)
    assert consent == RoutineConsent(INSTRUCTIONS, ("Allowed by you: delete a task",), ("Keep old ones? → No",))
    bob = (await register_user(cfg, "bob", "pw-123456")).id
    assert await reads.page(bob, routine.id) is None                     # another user's routine reads as none
    assert await StoreRoutineReads(RoutineStore(cfg, TalkStore(cfg)), store).page(user_id, routine.id) == \
        RoutineConsent(INSTRUCTIONS, ("Allowed by you: delete a task",), ())


# --- wiring -----------------------------------------------------------------------------------------------------


async def test_the_runner_hands_the_hooks_kit_to_a_routine_run(cfg):
    from roost.approvals.sessions import SessionOks
    from roost.approvals.store import ApprovalStore
    from roost.approvals.wiring import ApprovalWiring
    from roost.bots.store import BotStore
    from roost.llm.scripted import ScriptedModel
    from roost.routines.hooks import RoutineHooks
    from roost.routines.runs import RoutineRunStore
    from roost.talk.runner import TurnRunner
    from roost.talk.turn import RunInputs

    kit = RoutineReviewKit(Reads(), RoutineReviewStore(cfg))
    hooks = RoutineHooks(TalkStore(cfg), EventHub(cfg), RoutineRunStore(cfg), RoutineStore(cfg, TalkStore(cfg)),
                         review=kit)
    runner = TurnRunner(cfg, BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg), ScriptedModel(),
                        ActivityBoard(), approvals=ApprovalWiring(ApprovalStore(cfg), SessionOks()), routines=hooks)
    user_id, bot_id, _ = await _routine_rig(cfg)
    bot = await BotStore(cfg).get(user_id, bot_id)
    inputs = await runner._with_approval(user_id, bot, RunInputs())
    assert inputs.routine_review is kit


def test_the_app_wires_the_reviewer_reads_and_the_skip_store():
    from fastapi.testclient import TestClient

    from roost.gateway.app import create_app

    with TestClient(create_app()) as client:
        kit = client.app.state.routine_hooks.review
        assert isinstance(kit, RoutineReviewKit) and isinstance(kit.reads, StoreRoutineReads)
        assert kit.store is client.app.state.routine_review_store
