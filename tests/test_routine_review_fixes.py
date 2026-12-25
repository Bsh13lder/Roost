"""The smart reviewer's final-review fixes.

- A skip of a change that names only a record id keeps the record's own title in its step's title, so Do it is
  never blind; its arguments stay exactly the call the bot made.
- An Allow whose allowance write fails leaves the skip ``failed``, never ``done`` with nothing run.
- A stored skip is published live as a ``routine_skip`` frame.
- The reviewer reads the record's own words for money and project changes too, never a bare id.
- The reviewer's prompt names the owner's earlier answers as the owner's words."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import AsyncIterator

import pytest

from roost.approvals.models import ApprovalState, PendingCall
from roost.bots.status import ActivityBoard
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.routine_review import run as review_run
from roost.routine_review.check import ROUTINE_REVIEW_SYSTEM
from roost.routine_review.guard import ROUTINE_SKIPPED_TEXT, RoutinePage, RoutineReviewGuard, kept_step
from roost.routine_review.reads import RoutineConsent
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.service import RoutineReviewService
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.standing.models import StandingState
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.gate import Gate
from roost.talk.run_steps import RunSteps
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_runner import ToolRunner
from roost.talk.verdict import Verdict
from roost.tasks.service import TaskService
from roost.tasks.store import TaskStore
from roost.work.runs import madrid_today
from team_helpers import make_bot

INSTRUCTIONS = "Each morning tidy my tasks: close the ones that are done."
_ALL = frozenset(CATALOG)


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


class Saying:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


class Reads:
    async def page(self, user_id: str, routine_id: str) -> RoutineConsent | None:
        return RoutineConsent(INSTRUCTIONS, (), ())


async def _rig(cfg):
    user_id = (await register_user(cfg, "alice", "pw-123456")).id
    bot = await make_bot(cfg, user_id, "Tidy")
    routine = await RoutineStore(cfg, TalkStore(cfg)).create(user_id, RoutineDraft(
        bot_id=bot.id, name="Tidy", instructions=INSTRUCTIONS,
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    return user_id, bot.id, routine


def _runner(cfg, user_id, bot_id, routine, worker, *, store, events):
    domain = build_domain_tools(cfg, events)
    run_steps = RunSteps(events, user_id=user_id, bot_id=bot_id, thread_id=routine.thread_id, run_id="run-1")
    standing = StandingState(routine.id, INSTRUCTIONS, (), madrid_today(datetime.now(timezone.utc)))
    state = ApprovalState("auto_edit", frozenset(), True, standing=standing)  # type: ignore[arg-type]
    return ToolRunner(
        user_id=user_id, bot_id=bot_id, desk=DeskFactory(cfg).for_bot(bot_id),
        gate=Gate(cfg, routine_review=RoutineReviewGuard(worker)), activity=ActivityBoard(), events=events,
        allowed=_ALL, tainted=True, domain=domain, approval=state, thread_id=routine.thread_id, run_id="run-1",
        from_routine=True, run_steps=run_steps, routine_review=RoutineReviewKit(Reads(), store)), domain


def _clean(user_id: str, bot_id: str) -> RecordContext:
    return RecordContext(user_id=user_id, bot_id=bot_id, tainted=False)


async def _task(cfg, domain, user_id: str, bot_id: str, title: str) -> str:
    await domain.run("add_task", {"title": title}, _clean(user_id, bot_id))
    tasks = await TaskService(TaskStore(cfg), EventHub(cfg)).list(user_id, status="open")
    return next(task.id for task in tasks if task.title == title)


def _call(name: str, arguments: dict) -> ToolCallRequested:
    return ToolCallRequested(id="c1", name=name, arguments=arguments)


# --- 1. a skip keeps the record's own title ----------------------------------------------------------------------


async def test_a_skipped_delete_task_keeps_the_tasks_title_and_its_exact_arguments(cfg):
    user_id, bot_id, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    runner, domain = _runner(cfg, user_id, bot_id, routine, Saying("ask"), store=store, events=EventHub(cfg))
    task_id = await _task(cfg, domain, user_id, bot_id, "Pay the rent")
    assert await runner.run(_call("delete_task", {"task": task_id})) == ROUTINE_SKIPPED_TEXT
    (skip,) = await store.skips_for_run(user_id, "run-1")
    assert skip.step.title == "Delete a task: “Pay the rent”"
    assert task_id not in skip.step.title
    assert skip.step.arguments == {"task": task_id}


# --- 3. a stored skip is published live --------------------------------------------------------------------------


async def test_a_stored_skip_is_published_as_a_routine_skip_frame(cfg):
    user_id, bot_id, routine = await _rig(cfg)
    store, events = RoutineReviewStore(cfg), EventHub(cfg)
    frames: list[dict] = []
    events.add_listener(lambda _user, frame: frames.append(frame))
    runner, domain = _runner(cfg, user_id, bot_id, routine, Saying("ask"), store=store, events=events)
    task_id = await _task(cfg, domain, user_id, bot_id, "Pay the rent")
    await runner.run(_call("complete_task", {"task": task_id}))
    (skip,) = await store.skips_for_run(user_id, "run-1")
    published = [f for f in frames if f.get("type") == "routine_skip"]
    assert len(published) == 1
    assert published[0]["skip"]["id"] == skip.id and published[0]["skip"]["state"] == "open"


async def test_a_skip_kept_with_no_hub_wired_still_returns_the_skipped_text(cfg):
    user_id, bot_id, routine = await _rig(cfg)
    store = RoutineReviewStore(cfg)
    step = PendingCall(tool="delete_task", arguments={"task": "t1"}, topic="tasks", title="Delete a task")
    verdict = Verdict("never", "routine_skipped", ROUTINE_SKIPPED_TEXT, step=step)
    ctx = RecordContext(user_id=user_id, bot_id=bot_id, tainted=True, run_id="run-1", thread_id=routine.thread_id)
    text = await review_run.keep_skip(RoutineReviewKit(Reads(), store), verdict, ctx, routine.id)
    assert text == ROUTINE_SKIPPED_TEXT and len(await store.skips_for_run(user_id, "run-1")) == 1


# --- 2. an Allow whose allowance write fails ---------------------------------------------------------------------


class _AllowanceFails(RoutineReviewStore):
    async def add_allowance(self, user_id: str, routine_id: str, tool: str, *, host: str | None = None):
        raise RuntimeError("SECRET-ALLOWANCE-WORDS")


class _NeverRuns:
    calls = 0

    async def run(self, *args, **kwargs):
        _NeverRuns.calls += 1
        raise AssertionError("nothing runs when the allowance fails")


async def test_an_allow_whose_allowance_write_fails_ends_failed_and_raises(cfg, caplog):
    user_id, bot_id, routine = await _rig(cfg)
    store = _AllowanceFails(cfg)
    step = PendingCall(tool="delete_task", arguments={"task": "t1"}, topic="tasks", title="Delete a task")
    skip = await store.add_skip(user_id, bot_id=bot_id, routine_id=routine.id, run_id="run-1",
                                thread_id=routine.thread_id, step=step)
    service = RoutineReviewService(store, _NeverRuns(), EventHub(cfg), RoutineStore(cfg, TalkStore(cfg)))
    with caplog.at_level(logging.WARNING), pytest.raises(RuntimeError):
        await service.allow_and_do(user_id, skip.id)
    assert (await store.get_skip(user_id, skip.id)).state == "failed"
    assert _NeverRuns.calls == 0
    assert "RuntimeError" in caplog.text and "SECRET-ALLOWANCE-WORDS" not in caplog.text


# --- 4. money and project changes name their record --------------------------------------------------------------


async def _expense_id(domain, ctx: RecordContext, **arguments) -> str:
    outcome = await domain.run("log_expense", arguments, ctx)
    found = re.search(r"\(id=([^)]+)\)", outcome.text)
    assert found is not None, outcome.text
    return found.group(1)


async def test_money_changes_name_the_expense_by_its_words_and_amount(cfg):
    user_id, bot_id, _ = await _rig(cfg)
    domain = build_domain_tools(cfg, EventHub(cfg))
    ctx = _clean(user_id, bot_id)
    lunch = await _expense_id(domain, ctx, amount="12.50", note="Lunch", project="Trip")
    taxi = await _expense_id(domain, ctx, amount="30", vendor="Cabify", project="Trip")
    bare = await _expense_id(domain, ctx, amount="7", project="Trip")
    assert await domain.target_title("update_expense", {"expense": lunch, "amount": "13"}, ctx) == "Lunch · 12.50 EUR"
    assert await domain.target_title("delete_expense", {"expense": taxi}, ctx) == "Cabify · 30.00 EUR"
    assert await domain.target_title("delete_expense", {"expense": bare}, ctx) == "7.00 EUR"
    assert await domain.target_title("delete_expense", {"expense": "nope"}, ctx) is None
    assert await domain.target_title("delete_expense", {"wrong": 1}, ctx) is None
    bob = (await register_user(cfg, "bob", "pw-123456")).id
    assert await domain.target_title("delete_expense", {"expense": lunch}, _clean(bob, bot_id)) is None


async def test_project_changes_name_the_project(cfg):
    user_id, bot_id, _ = await _rig(cfg)
    domain = build_domain_tools(cfg, EventHub(cfg))
    ctx = _clean(user_id, bot_id)
    await domain.run("create_project", {"name": "Kitchen"}, ctx)
    assert await domain.target_title("set_budget", {"project": "kitchen", "amount": "500"}, ctx) == "Kitchen"
    assert await domain.target_title("update_project", {"project": "Kitchen", "color": "red"}, ctx) == "Kitchen"
    assert await domain.target_title("add_topup", {"project": "Kitchen", "amount": "50"}, ctx) == "Kitchen"
    assert await domain.target_title("update_project", {"project": "Garden"}, ctx) is None
    assert await domain.target_title("list_projects", {}, ctx) is None
    bob = (await register_user(cfg, "bob", "pw-123456")).id
    assert await domain.target_title("set_budget", {"project": "Kitchen", "amount": "1"}, _clean(bob, bot_id)) is None


# --- 5. the prompt names the earlier answers ---------------------------------------------------------------------


def test_the_system_prompt_names_the_owners_earlier_answers_as_the_owners_words():
    assert "earlier answers" in ROUTINE_REVIEW_SYSTEM
    owner_part = ROUTINE_REVIEW_SYSTEM.split("those are the owner's words")[0]
    assert "instructions" in owner_part and "allowances" in owner_part and "answers" in owner_part


def test_a_skipped_step_change_names_its_task_not_the_step():
    step = PendingCall(tool="delete_step", arguments={"task": "t1", "step": "s1"}, topic="tasks", title="Delete a step")
    page = RoutinePage(instructions="Tidy my tasks", allowances=(), answers=(), step=step, record="Pay the rent")
    kept = kept_step(page)
    assert kept.title == "Delete a step in task: “Pay the rent”"
    assert kept.arguments == step.arguments
