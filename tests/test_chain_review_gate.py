"""Chains in the gate (smart reviewer 2, step 5): a handoff or room run that read web content and would meet D3's
refusal on a record change goes to the routine reviewer, with consent read at the root of the chain.

``GateContext.chain`` marks a run made of handoff items or a room run. ``may_chain_review`` sends a tainted
``ROUTINE_REVIEW_TOOLS`` call there (same verdicts as a routine, A5). Ask mode keeps D3's sibling, ``needs_your_ok``.
A chain with no root consent is skipped with no model call. ``ROOST_ROUTINE_REVIEWER=off`` brings D3 back (A9)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, AsyncIterator

import pytest

from roost.approvals.models import ApprovalState
from roost.bots.status import ActivityBoard
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.routine_review.chain import ChainReads
from roost.routine_review.check import CHAIN_REVIEW_SYSTEM, ROUTINE_REVIEW_SYSTEM
from roost.routine_review.constants import ROUTINE_REVIEWER_ENV
from roost.routine_review.guard import ROUTINE_SKIPPED_TEXT, RoutineReviewGuard
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.store import RoutineReviewStore
from roost.routines.runs import RoutineRunStore
from roost.routines.store import RoutineStore
from roost.standing.models import StandingState
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.gate import TAINTED_CHANGE_TEXT, Gate, GateContext, judge
from roost.talk.run_kinds import chain_run
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_runner import ToolRunner
from roost.talk.turn import RunInputs, _chain_run
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.rooms.models import RoomContext
from roost.tasks.service import TaskService
from roost.tasks.store import TaskStore
from roost.work.models import WorkDraft, WorkItem, WorkKind
from roost.work.queue import WorkQueue
from team_helpers import make_bot

_ALL = frozenset(CATALOG)
ASK = "close my done tasks, the Buy milk one is done"


class Saying:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _state(mode: str = "auto_edit", *, standing: StandingState | None = None) -> ApprovalState:
    return ApprovalState(mode, frozenset(), False, standing=standing)  # type: ignore[arg-type]


def _ctx(state: ApprovalState | None = None, **over: Any) -> GateContext:
    fields: dict[str, Any] = {"tainted": True, "chain": True, **over}
    return GateContext(allowed=_ALL, approval=state or _state(), **fields)


def _verdict(name: str, ctx: GateContext, arguments: dict | None = None) -> tuple[str, str]:
    verdict = judge(CATALOG.get(name), name, arguments or {"task": "t1"}, ctx)
    return verdict.decision, verdict.reason


def test_a_tainted_record_change_in_a_handoff_becomes_routine_review():
    ctx = _ctx()
    assert chain_run(ctx)
    assert _verdict("update_task", ctx) == ("do", "routine_review")
    assert _verdict("delete_note", ctx, {"note": "n1"}) == ("do", "routine_review")
    assert _verdict("update_task", GateContext(allowed=_ALL, tainted=True, chain=True)) == ("do", "routine_review")
    assert _verdict("forget", ctx, {"memory_id": "m1"}) == ("never", "tainted_change")       # not a record
    assert _verdict("update_routine", ctx, {"routine": "r1"}) == ("never", "tainted_refused")
    assert _verdict("update_task", _ctx(tainted=False)) == ("do", "auto_edit")                # clean: no check
    assert _verdict("update_task", _ctx(chain=False)) == ("never", "tainted_change")          # not a chain: D3


def test_same_in_a_room_run():
    handoff = WorkItem(id="h", user_id="u", bot_id="b", thread_id="t", kind=WorkKind.HANDOFF, origin="o", body="",
                       tainted=False, depth=1, parent_item_id="p", message_id=None, state="claimed",  # type: ignore[arg-type]
                       run_id=None, inflight=None, result=None, result_tainted=False, created_at="", updated_at="")
    post = replace(handoff, kind=WorkKind.ROOM_POST, parent_item_id=None)
    message = replace(handoff, kind=WorkKind.MESSAGE, parent_item_id=None)
    room = RoomContext(room_id="r", name="Ops", members=(), coordinator_id="b")
    assert _chain_run(RunInputs(items=(handoff,)))
    assert _chain_run(RunInputs(items=(post,), room=room))
    assert not _chain_run(RunInputs(items=(message,)))
    assert not _chain_run(RunInputs(items=(handoff, message)))
    assert not _chain_run(RunInputs())
    assert _verdict("complete_task", _ctx()) == ("do", "routine_review")


def test_ask_mode_keeps_needs_your_ok():
    assert _verdict("update_task", _ctx(_state("ask"))) == ("never", "needs_your_ok")
    assert _verdict("delete_task", _ctx(_state("plan"))) == ("never", "needs_your_ok")


def test_env_off_restores_d3(monkeypatch):
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "off")
    assert _verdict("update_task", _ctx()) == ("never", "tainted_change")
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "on")
    assert _verdict("update_task", _ctx()) == ("do", "routine_review")


def test_owner_chat_and_routine_runs_are_unchanged():
    owner = ApprovalState("auto_edit", frozenset(), True)  # type: ignore[arg-type]
    yours = GateContext(allowed=_ALL, tainted=True, approval=owner, owner_chat=True, chain=True)
    assert not chain_run(yours)
    assert _verdict("update_task", yours) == ("do", "owner_chat_change")
    routine = _state(standing=StandingState("r1", "tidy", (), "2026-11-25"))
    in_routine = GateContext(allowed=_ALL, tainted=True, approval=routine, chain=True)
    assert not chain_run(in_routine)
    assert _verdict("update_task", in_routine) == ("do", "routine_review")


# --- the tool runner -------------------------------------------------------------------------------------------


class Rig:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.queue = WorkQueue(cfg)
        self.talk = TalkStore(cfg)
        self.store = RoutineReviewStore(cfg)
        reads = StoreRoutineReads(RoutineStore(cfg, self.talk), self.store)
        self.kit = RoutineReviewKit(reads, self.store,
                                    chains=ChainReads(self.queue, RoutineRunStore(cfg), reads, self.talk, cfg))

    async def said(self, user_id: str, thread_id: str) -> str:
        return (await self.talk.list_messages(user_id, thread_id))[-1].id

    async def item(self, user_id: str, bot_id: str, thread_id: str, kind: WorkKind,
                   parent: WorkItem | None = None, message_id: str | None = None) -> WorkItem:
        return await self.queue.enqueue(user_id, WorkDraft(
            bot_id=bot_id, thread_id=thread_id, kind=kind, origin="test", body="do it",
            depth=0 if parent is None else parent.depth + 1, parent_item_id=None if parent is None else parent.id,
            message_id=message_id))

    def runner(self, user_id: str, bot_id: str, thread_id: str, items: tuple[WorkItem, ...], worker: Saying):
        events = EventHub(self.cfg)
        domain = build_domain_tools(self.cfg, events)
        return ToolRunner(
            user_id=user_id, bot_id=bot_id, desk=DeskFactory(self.cfg).for_bot(bot_id),
            gate=Gate(self.cfg, routine_review=RoutineReviewGuard(worker)), activity=ActivityBoard(), events=events,
            allowed=_ALL, tainted=True, domain=domain, approval=_state(), thread_id=thread_id, run_id="run-1",
            routine_review=self.kit, chain_items=items), domain


async def _user(cfg) -> str:
    return (await register_user(cfg, "alice", "pw-123456")).id


async def _task(cfg, domain, user_id: str, bot_id: str, title: str) -> str:
    await domain.run("add_task", {"title": title}, RecordContext(user_id=user_id, bot_id=bot_id, tainted=False))
    tasks = await TaskService(TaskStore(cfg), EventHub(cfg)).list(user_id, status="open")
    return next(task.id for task in tasks if task.title == title)


async def _open_ids(cfg, user_id: str) -> list[str]:
    return [t.id for t in await TaskService(TaskStore(cfg), EventHub(cfg)).list(user_id, status="open")]


async def _handoff_rig(cfg, rig: Rig):
    user_id = await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await rig.talk.create_thread(user_id, chief.id)
    await rig.talk.add_message(user_id, chat.id, "user", ASK)
    asked = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE,
                         message_id=await rig.said(user_id, chat.id))
    peer = await rig.talk.find_or_create_peer_thread(user_id, helper.id, chief.id, title="From Chief")
    handoff = await rig.item(user_id, helper.id, peer.id, WorkKind.HANDOFF, asked)
    return user_id, helper.id, chat.id, peer.id, handoff


async def test_a_fitting_handoff_change_runs_on_your_words_with_the_chain_prompt(cfg):
    rig = Rig(cfg)
    user_id, bot_id, chat_id, peer_id, handoff = await _handoff_rig(cfg, rig)
    worker = Saying("fits")
    runner, domain = rig.runner(user_id, bot_id, peer_id, (handoff,), worker)
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    await runner.run(ToolCallRequested(id="c1", name="complete_task", arguments={"task": task_id}))
    assert await _open_ids(cfg, user_id) == []
    request = worker.requests[0]
    assert request.system == CHAIN_REVIEW_SYSTEM != ROUTINE_REVIEW_SYSTEM
    assert f"<owner_words>\n<message>{ASK}</message>\n</owner_words>" in request.turns[-1].text
    assert "<instructions>" not in request.turns[-1].text


async def test_a_no_in_a_handoff_is_kept_as_a_handoff_skip_for_your_chat(cfg):
    rig = Rig(cfg)
    user_id, bot_id, chat_id, peer_id, handoff = await _handoff_rig(cfg, rig)
    runner, domain = rig.runner(user_id, bot_id, peer_id, (handoff,), Saying("ask"))
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    text = await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id}))
    assert text == ROUTINE_SKIPPED_TEXT
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    assert (skip.source, skip.routine_id, skip.chat_thread_id, skip.thread_id) == ("handoff", None, chat_id, peer_id)
    assert await _open_ids(cfg, user_id) == [task_id]


async def test_a_room_runs_skip_is_a_room_skip(cfg):
    rig = Rig(cfg)
    user_id = await _user(cfg)
    lead = await make_bot(cfg, user_id, "Lead")
    room = await rig.talk.create_thread(user_id, lead.id, title="Ops", kind="room")
    await rig.talk.add_message(user_id, room.id, "user", "mark the invoices paid")
    post = await rig.item(user_id, lead.id, room.id, WorkKind.ROOM_POST,
                         message_id=await rig.said(user_id, room.id))
    runner, domain = rig.runner(user_id, lead.id, room.id, (post,), Saying("ask"))
    task_id = await _task(cfg, domain, user_id, lead.id, "Buy milk")
    assert await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id})) \
        == ROUTINE_SKIPPED_TEXT
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    assert (skip.source, skip.routine_id, skip.chat_thread_id) == ("room", None, room.id)


async def test_no_consent_is_skipped_with_no_model_call(cfg):
    rig = Rig(cfg)
    user_id = await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    peer = await rig.talk.find_or_create_peer_thread(user_id, helper.id, chief.id, title="From Chief")
    mention = await rig.item(user_id, helper.id, peer.id, WorkKind.HANDOFF)   # its own root: no chat of yours
    worker = Saying("fits")
    runner, domain = rig.runner(user_id, helper.id, peer.id, (mention,), worker)
    task_id = await _task(cfg, domain, user_id, helper.id, "Buy milk")
    text = await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id}))
    assert text == TAINTED_CHANGE_TEXT and worker.requests == []
    assert await rig.store.skips_for_run(user_id, "run-1") == ()
    assert await _open_ids(cfg, user_id) == [task_id]
    assert NEEDS_YOUR_OK_TEXT != text
