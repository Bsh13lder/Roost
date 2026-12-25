"""Chain skips (smart reviewer 2, Task 8, R5.1 / A4): a handoff or room run's change the reviewer did not run is
kept in the one skip store with its chain's ``source``, and posted as a ``skip_note`` line with Do it · Dismiss in
the chat where your words started the chain (your 1:1 chat, or the room). A chain a routine started posts no line:
its skip carries the routine's id and is listed in that routine run's Report. Do it runs the stored change with
``skip_done``; the line never reaches the model and previews in the chat list in fixed words."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from roost.approvals.executor import ApprovedCalls
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.events.hub import EventHub
from roost.llm.types import ToolCallRequested
from roost.routine_review.guard import ROUTINE_SKIPPED_TEXT
from roost.routine_review.notes import SKIP_NOTE_KIND, SKIP_NOTE_PREVIEW, SkipNotes, skip_note_text
from roost.routine_review.service import RoutineReviewService
from roost.routines.models import RoutineDraft
from roost.routines.runs import RoutineRunStore
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.talk.chats import chat_preview
from roost.talk.gate import TAINTED_CHANGE_TEXT, Gate
from roost.talk.turn import _chat_turn_for
from roost.work.models import WorkDraft, WorkItem, WorkKind

from team_helpers import make_bot
from test_chain_review_gate import ASK, Rig, Saying, _open_ids, _task, _user

SLOT = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _noting(cfg) -> Rig:
    rig = Rig(cfg)
    rig.kit = replace(rig.kit, notes=SkipNotes(rig.talk, BotStore(cfg)))
    return rig


async def _item(rig: Rig, user_id: str, bot_id: str, thread_id: str, kind: WorkKind,
                parent: WorkItem | None = None) -> WorkItem:
    """A queued item; a chain's root carries the message it was started by (your newest in its thread)."""
    said = None if parent is not None else next(iter(reversed(await rig.talk.list_messages(user_id, thread_id))), None)
    return await rig.queue.enqueue(user_id, WorkDraft(
        bot_id=bot_id, thread_id=thread_id, kind=kind, origin="test", body="do it",
        depth=0 if parent is None else parent.depth + 1, parent_item_id=None if parent is None else parent.id,
        message_id=None if said is None else said.id))


async def _handoff_rig(cfg, rig: Rig):
    user_id = await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await rig.talk.create_thread(user_id, chief.id)
    await rig.talk.add_message(user_id, chat.id, "user", ASK)
    asked = await _item(rig, user_id, chief.id, chat.id, WorkKind.MESSAGE)
    peer = await rig.talk.find_or_create_peer_thread(user_id, helper.id, chief.id, title="From Chief")
    handoff = await _item(rig, user_id, helper.id, peer.id, WorkKind.HANDOFF, asked)
    return user_id, helper.id, chat.id, peer.id, handoff


async def _notes(rig: Rig, user_id: str, thread_id: str):
    return [m for m in await rig.talk.list_messages(user_id, thread_id) if m.kind == SKIP_NOTE_KIND]


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return [tuple(r) for r in con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()]
    finally:
        con.close()


async def _handoff_skip(cfg):
    rig = _noting(cfg)
    user_id, bot_id, chat_id, peer_id, handoff = await _handoff_rig(cfg, rig)
    runner, domain = rig.runner(user_id, bot_id, peer_id, (handoff,), Saying("ask"))
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    text = await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id}))
    return rig, user_id, bot_id, chat_id, peer_id, task_id, domain, text


async def test_a_handoff_skip_is_kept_with_source_handoff_and_a_line_in_your_chat(cfg):
    rig, user_id, bot_id, chat_id, peer_id, task_id, _domain, text = await _handoff_skip(cfg)
    assert text == ROUTINE_SKIPPED_TEXT
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    assert (skip.source, skip.routine_id, skip.chat_thread_id) == ("handoff", None, chat_id)
    [note] = await _notes(rig, user_id, chat_id)
    body = json.loads(note.body)
    assert body == {"skip_id": skip.id, "title": skip.step.title,
                    "text": f"Helper didn't run this, since it didn't fit what you asked: {skip.step.title}"}
    assert skip.step.title == "Delete a task: “Buy milk”"
    assert (note.role, note.tainted, note.author_bot_id) == ("activity", True, bot_id)
    assert await _notes(rig, user_id, peer_id) == []
    assert await _open_ids(cfg, user_id) == [task_id]


async def test_a_room_skip_posts_in_the_room(cfg):
    rig = _noting(cfg)
    user_id = await _user(cfg)
    lead = await make_bot(cfg, user_id, "Lead")
    room = await rig.talk.create_thread(user_id, lead.id, title="Ops", kind="room")
    await rig.talk.add_message(user_id, room.id, "user", "mark the invoices paid")
    post = await _item(rig, user_id, lead.id, room.id, WorkKind.ROOM_POST)
    runner, domain = rig.runner(user_id, lead.id, room.id, (post,), Saying("ask"))
    task_id = await _task(cfg, domain, user_id, lead.id, "Buy milk")
    text = await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id}))
    assert text == ROUTINE_SKIPPED_TEXT
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    assert skip.source == "room"
    [note] = await _notes(rig, user_id, room.id)
    assert json.loads(note.body)["skip_id"] == skip.id
    assert json.loads(note.body)["text"].startswith("Lead didn't run this")


async def test_a_routine_rooted_handoff_skip_posts_no_line_and_shows_in_the_routines_report(cfg):
    rig = _noting(cfg)
    user_id = await _user(cfg)
    bot, helper = await make_bot(cfg, user_id, "Tidy"), await make_bot(cfg, user_id, "Helper")
    routines, runs = RoutineStore(cfg, rig.talk), RoutineRunStore(cfg)
    routine = await routines.create(user_id, RoutineDraft(
        bot_id=bot.id, name="Tidy", instructions="Each morning tidy my notes.",
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    started = await _item(rig, user_id, bot.id, routine.thread_id, WorkKind.ROUTINE)
    await runs.record(user_id, routine, SLOT, "running", work_item_id=started.id)
    peer = await rig.talk.find_or_create_peer_thread(user_id, helper.id, bot.id, title="From Tidy")
    handoff = await _item(rig, user_id, helper.id, peer.id, WorkKind.HANDOFF, started)
    runner, domain = rig.runner(user_id, helper.id, peer.id, (handoff,), Saying("ask"))
    task_id = await _task(cfg, domain, user_id, helper.id, "Buy milk")
    await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id}))
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    assert (skip.source, skip.routine_id, skip.chat_thread_id) == ("handoff", routine.id, None)
    for thread_id in (routine.thread_id, peer.id):
        assert await _notes(rig, user_id, thread_id) == []
    assert [s.id for s in await rig.store.skips_since(user_id, routine.id, "2000-01-01T00:00:00+00:00")] == [skip.id]


async def test_do_on_a_handoff_skip_runs_the_stored_change_with_skip_done(cfg):
    rig, user_id, _bot, _chat, _peer, task_id, domain, _ = await _handoff_skip(cfg)
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    events = EventHub(cfg)
    frames: list[dict] = []
    events.add_listener(lambda _user, frame: frames.append(frame))
    executor = ApprovedCalls(domain, Gate(cfg), rig.talk, events)
    service = RoutineReviewService(rig.store, executor, events, RoutineStore(cfg, rig.talk))
    done = await service.do(user_id, skip.id)
    assert done is not None and done.skip.state == "done"
    assert await _open_ids(cfg, user_id) == []
    assert ("delete_task", "do", "skip_done") in _audit(cfg)
    closed = [f["skip"] for f in frames if f.get("type") == "routine_skip"]
    assert closed[-1]["id"] == skip.id and closed[-1]["state"] == "done"   # the line's chips update live


async def test_a_dismissed_handoff_skip_is_published_closed(cfg):
    rig, user_id, *_ = await _handoff_skip(cfg)
    [skip] = await rig.store.skips_for_run(user_id, "run-1")
    events = EventHub(cfg)
    frames: list[dict] = []
    events.add_listener(lambda _user, frame: frames.append(frame))
    service = RoutineReviewService(rig.store, None, events, RoutineStore(cfg, rig.talk))  # type: ignore[arg-type]
    await service.dismiss(user_id, skip.id)
    assert [f["skip"]["state"] for f in frames if f.get("type") == "routine_skip"] == ["dismissed"]


async def test_skip_note_is_never_replayed_to_the_model(cfg):
    rig, user_id, bot_id, chat_id, *_ = await _handoff_skip(cfg)
    [note] = await _notes(rig, user_id, chat_id)
    assert _chat_turn_for(note, bot_id, {}) is None
    assert chat_preview(note) == (SKIP_NOTE_PREVIEW, "notice")
    assert "Buy milk" not in SKIP_NOTE_PREVIEW


async def test_skips_past_the_per_run_cap_post_no_more_lines(cfg, monkeypatch):
    monkeypatch.setattr("roost.routine_review.run.ROUTINE_SKIPS_PER_RUN_MAX", 1)
    rig = _noting(cfg)
    user_id, bot_id, chat_id, peer_id, handoff = await _handoff_rig(cfg, rig)
    runner, domain = rig.runner(user_id, bot_id, peer_id, (handoff,), Saying("ask"))
    first = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    second = await _task(cfg, domain, user_id, bot_id, "Buy bread")
    assert await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": first})) \
        == ROUTINE_SKIPPED_TEXT
    assert await runner.run(ToolCallRequested(id="c2", name="delete_task", arguments={"task": second})) \
        == TAINTED_CHANGE_TEXT
    assert len(await rig.store.skips_for_run(user_id, "run-1")) == 1
    assert len(await _notes(rig, user_id, chat_id)) == 1


async def test_a_note_that_cannot_be_posted_keeps_the_skip(cfg, monkeypatch):
    async def broken(*_a, **_k):
        raise RuntimeError("db is gone")
    rig = _noting(cfg)
    user_id, bot_id, chat_id, peer_id, handoff = await _handoff_rig(cfg, rig)
    runner, domain = rig.runner(user_id, bot_id, peer_id, (handoff,), Saying("ask"))
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    monkeypatch.setattr(rig.talk, "add_message", broken)
    text = await runner.run(ToolCallRequested(id="c1", name="delete_task", arguments={"task": task_id}))
    assert text == ROUTINE_SKIPPED_TEXT
    assert len(await rig.store.skips_for_run(user_id, "run-1")) == 1


def test_the_note_text_names_the_bot_and_the_title():
    assert skip_note_text("Scout", "Delete a note") == \
        "Scout didn't run this, since it didn't fit what you asked: Delete a note"
