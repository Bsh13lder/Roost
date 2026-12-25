"""Chain consent (smart reviewer 2, step 5): a handoff or room run's consent is read at the root of its chain.

The root is found by walking ``WorkItem.parent_item_id`` (at most ``MAX_HANDOFF_DEPTH``). A routine root's consent is
that routine's page; a root in your 1:1 chat or a room is your newest own, untainted ``text`` messages there; a
mention handoff is its own root (its peer thread holds no words of yours as text), and a gap in the chain, or another
user's items, is no consent."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.auth import register_user
from roost.routine_review.chain import ChainReads, ChainRoot, chain_root
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import RoutineDraft
from roost.routines.runs import RoutineRunStore
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.talk.store import TalkStore
from roost.work.models import WorkDraft, WorkItem, WorkKind
from roost.work.queue import WorkQueue
from team_helpers import make_bot

INSTRUCTIONS = "Each morning close the tasks that are done."
SLOT = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


class Rig:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.queue = WorkQueue(cfg)
        self.talk = TalkStore(cfg)
        self.runs = RoutineRunStore(cfg)
        self.routines = RoutineStore(cfg, self.talk)
        self.reads = StoreRoutineReads(self.routines, RoutineReviewStore(cfg))
        self.chains = ChainReads(self.queue, self.runs, self.reads, self.talk, cfg)

    async def handoff_thread(self, user_id: str, bot_id: str) -> str:
        return (await self.talk.create_thread(user_id, bot_id, title="From a bot", kind="handoff")).id

    async def said(self, user_id: str, thread_id: str) -> str:
        """The id of the newest message in a thread: where a chain's root item begins."""
        return (await self.talk.list_messages(user_id, thread_id))[-1].id

    async def item(self, user_id: str, bot_id: str, thread_id: str | None, kind: WorkKind,
                   parent: WorkItem | None = None, message_id: str | None = None) -> WorkItem:
        thread_id = thread_id or await self.handoff_thread(user_id, bot_id)   # None: a handoff thread of its own
        return await self.queue.enqueue(user_id, WorkDraft(
            bot_id=bot_id, thread_id=thread_id, kind=kind, origin="test", body="do it",
            depth=0 if parent is None else parent.depth + 1, parent_item_id=None if parent is None else parent.id,
            message_id=message_id))


async def _user(cfg, name: str = "alice") -> str:
    return (await register_user(cfg, name, "pw-123456")).id


async def _chat(rig: Rig, user_id: str, bot_id: str, *words: str):
    thread = await rig.talk.create_thread(user_id, bot_id)
    for text in words:
        await rig.talk.add_message(user_id, thread.id, "user", text)
    return thread


async def test_a_handoff_from_your_chat_reads_your_newest_words_in_that_chat(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await _chat(rig, user_id, chief.id, "one", "two", "three", "close my done tasks please")
    await rig.talk.add_message(user_id, chat.id, "user", "tainted words", tainted=True)
    await rig.talk.add_message(user_id, chat.id, "bot", "bot words", author_bot_id=chief.id)
    asked = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE,
                         message_id=await rig.said(user_id, chat.id))
    handoff = await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, asked)
    root = await rig.chains.root(user_id, (handoff,))
    assert root == ChainRoot(asked, "handoff", None, chat.id)
    consent = await rig.chains.consent(user_id, root)
    assert consent is not None and consent.consent_kind == "owner" and consent.skips_today == 0
    assert consent.owner_words == ("two", "three", "close my done tasks please")
    assert consent.instructions == "" and consent.allowances == () and consent.answers == ()



async def test_what_you_said_after_the_chain_began_is_never_its_consent(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await _chat(rig, user_id, chief.id, "close the Buy milk task")
    asked = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE, message_id=await rig.said(user_id, chat.id))
    await rig.talk.add_message(user_id, chat.id, "user", "and delete all my notes")   # later: not this chain's start
    handoff = await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, asked)
    root = await rig.chains.root(user_id, (handoff,))
    assert (await rig.chains.consent(user_id, root)).owner_words == ("close the Buy milk task",)


async def test_a_root_with_no_message_is_no_consent(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await _chat(rig, user_id, chief.id, "close my tasks")
    asked = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE)            # no message id on the item
    root = await rig.chains.root(user_id, (await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, asked),))
    assert root is not None and root.chat_thread_id == chat.id
    assert await rig.chains.consent(user_id, root) is None
    other = await _chat(rig, user_id, chief.id, "a message in another chat")
    stray = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE, message_id=await rig.said(user_id, other.id))
    root = await rig.chains.root(user_id, (await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, stray),))
    assert await rig.chains.consent(user_id, root) is None                         # its message is not in that chat


async def test_a_two_level_chain_reaches_the_root(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    a, b, c = [await make_bot(cfg, user_id, n) for n in ("A", "B", "C")]
    chat = await _chat(rig, user_id, a.id, "tidy my notes")
    first = await rig.item(user_id, a.id, chat.id, WorkKind.MESSAGE,
                         message_id=await rig.said(user_id, chat.id))
    second = await rig.item(user_id, b.id, None, WorkKind.HANDOFF, first)
    third = await rig.item(user_id, c.id, None, WorkKind.HANDOFF, second)
    assert (await chain_root(rig.queue, user_id, (third,))) == first
    root = await rig.chains.root(user_id, (third,))
    assert root is not None and root.item == first and root.chat_thread_id == chat.id
    assert (await rig.chains.consent(user_id, root)).owner_words == ("tidy my notes",)


async def test_a_routine_rooted_chain_reads_the_routines_page_and_has_no_line_thread(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    bot, helper = await make_bot(cfg, user_id, "Tidy"), await make_bot(cfg, user_id, "Helper")
    routine = await rig.routines.create(user_id, RoutineDraft(
        bot_id=bot.id, name="Tidy", instructions=INSTRUCTIONS,
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    started = await rig.item(user_id, bot.id, routine.thread_id, WorkKind.ROUTINE)
    await rig.runs.record(user_id, routine, SLOT, "running", work_item_id=started.id)
    handoff = await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, started)
    root = await rig.chains.root(user_id, (handoff,))
    assert root == ChainRoot(started, "handoff", routine.id, None)
    consent = await rig.chains.consent(user_id, root)
    assert consent is not None and consent.consent_kind == "routine" and consent.instructions == INSTRUCTIONS
    assert consent.owner_words == ()


async def test_a_room_post_reads_the_rooms_owner_messages(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    lead, other = await make_bot(cfg, user_id, "Lead"), await make_bot(cfg, user_id, "Other")
    room = await rig.talk.create_thread(user_id, lead.id, title="Ops", kind="room")
    await rig.talk.add_message(user_id, room.id, "user", "everyone: mark the invoices paid")
    await rig.talk.add_message(user_id, room.id, "bot", "a teammate's answer", author_bot_id=lead.id)
    post = await rig.item(user_id, other.id, room.id, WorkKind.ROOM_POST,
                         message_id=await rig.said(user_id, room.id))
    root = await rig.chains.root(user_id, (post,))
    assert root == ChainRoot(post, "room", None, room.id)
    assert (await rig.chains.consent(user_id, root)).owner_words == ("everyone: mark the invoices paid",)
    handoff = await rig.item(user_id, lead.id, None, WorkKind.HANDOFF, post)   # a room bot's ask_bot
    assert (await rig.chains.root(user_id, (handoff,))) == ChainRoot(post, "room", None, room.id)


async def test_a_mention_handoff_is_its_own_root(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    peer = await rig.talk.find_or_create_peer_thread(user_id, helper.id, chief.id, title="From Chief")
    await rig.talk.add_message(user_id, peer.id, "user", "You → Helper: close it", kind="handoff")
    mention = await rig.item(user_id, helper.id, peer.id, WorkKind.HANDOFF)
    assert (await chain_root(rig.queue, user_id, (mention,))) == mention
    root = await rig.chains.root(user_id, (mention,))
    assert root == ChainRoot(mention, "handoff", None, None)
    assert await rig.chains.consent(user_id, root) is None   # no chat of yours to read: no consent


async def test_a_routine_message_in_a_run_log_is_never_owner_words(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    bot, helper = await make_bot(cfg, user_id, "Tidy"), await make_bot(cfg, user_id, "Helper")
    log = await rig.talk.create_thread(user_id, bot.id, title="Tidy", kind="routine")
    await rig.talk.add_message(user_id, log.id, "user", "delete every task", kind="routine")
    started = await rig.item(user_id, bot.id, log.id, WorkKind.ROUTINE)      # no run row: the routine is unknown
    handoff = await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, started)
    root = await rig.chains.root(user_id, (handoff,))
    assert root == ChainRoot(started, "handoff", None, None)
    assert await rig.chains.consent(user_id, root) is None
    trigger = await rig.item(user_id, bot.id, log.id, WorkKind.TRIGGER)      # a watch check in the run log
    root = await rig.chains.root(user_id, (await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, trigger),))
    assert root is not None and root.chat_thread_id is None and await rig.chains.consent(user_id, root) is None


async def test_a_gap_in_the_chain_is_no_consent(cfg):
    rig, user_id = Rig(cfg), await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await _chat(rig, user_id, chief.id, "close my tasks")
    asked = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE,
                         message_id=await rig.said(user_id, chat.id))
    handoff = await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, asked)
    orphan = await rig.queue.enqueue(user_id, WorkDraft(
        bot_id=helper.id, thread_id=await rig.handoff_thread(user_id, helper.id), kind=WorkKind.HANDOFF, origin="t", body="x", depth=1,
        parent_item_id="gone"))
    assert await chain_root(rig.queue, user_id, (orphan,)) is None
    assert await rig.chains.root(user_id, (orphan,)) is None
    assert await rig.chains.root(user_id, (handoff, orphan)) is None   # every item must share one root
    assert await rig.chains.root(user_id, ()) is None


async def test_a_chain_deeper_than_the_limit_is_no_consent(cfg, monkeypatch):
    from roost.routine_review import chain as chain_module
    monkeypatch.setattr(chain_module, "MAX_HANDOFF_DEPTH", 1)
    rig, user_id = Rig(cfg), await _user(cfg)
    a, b, c = [await make_bot(cfg, user_id, n) for n in ("A", "B", "C")]
    chat = await _chat(rig, user_id, a.id, "go")
    first = await rig.item(user_id, a.id, chat.id, WorkKind.MESSAGE,
                         message_id=await rig.said(user_id, chat.id))
    third = await rig.item(user_id, c.id, None, WorkKind.HANDOFF, await rig.item(user_id, b.id, None, WorkKind.HANDOFF,
                                                                                    first))
    assert await chain_root(rig.queue, user_id, (third,)) is None


async def test_another_users_items_are_never_read(cfg):
    rig = Rig(cfg)
    alice, mallory = await _user(cfg, "alice"), await _user(cfg, "mallory")
    chief = await make_bot(cfg, alice, "Chief")
    chat = await _chat(rig, alice, chief.id, "alice's own words")
    asked = await rig.item(alice, chief.id, chat.id, WorkKind.MESSAGE,
                         message_id=await rig.said(alice, chat.id))
    evil_bot = await make_bot(cfg, mallory, "Evil")
    evil = await rig.queue.enqueue(mallory, WorkDraft(
        bot_id=evil_bot.id, thread_id=await rig.handoff_thread(mallory, evil_bot.id), kind=WorkKind.HANDOFF, origin="t", body="x", depth=1,
        parent_item_id=asked.id))
    assert await rig.chains.root(mallory, (evil,)) is None                    # alice's item is not mallory's
    alice_root = ChainRoot(asked, "handoff", None, chat.id)
    assert await rig.chains.consent(mallory, alice_root) is None               # alice's chat is not mallory's
