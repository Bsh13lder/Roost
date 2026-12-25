"""Chain consent (smart reviewer 2, step 5): where a handoff or room run's tainted record change reads its consent.

A handoff's ``WorkItem.parent_item_id`` links it to the item of the bot that asked, up to ``MAX_HANDOFF_DEPTH``
(A3); while it runs every ancestor is claimed and waiting, so the walk finds them all. The root (the item with no
parent) decides the consent:

- a ``routine`` root: that routine's page (its instructions, allowances and answers, through ``RoutineReads``), found
  by its run row (``RoutineRunStore.for_item``); a skip carries the routine's id and no line thread (A4);
- a root in your 1:1 chat (thread kind ``chat``): your own, untainted ``text`` messages there up to and including
  the root item's own message, the newest ``CHAIN_CONSENT_MESSAGES`` of them (``your_messages``, bounded by that
  message's ``seq``: what you said after the chain began never counts), the chat a skip's line goes to;
- a room post's root (a ``room_post`` item, or a root in a ``room`` thread): the same, in the room;
- a root item with no message id: no consent;
- a message of yours there longer than ``CHAIN_CONSENT_CHARS``: no consent (it is never cut);
- anything else (a mention handoff, whose peer thread holds no words of yours as text; a routine's run log with no run
  row; a watch check): no consent, so the reviewer skips with no model call.

Never text a bot wrote: ``your_messages`` reads only role ``user``, kind ``text``, no bot author, untainted. Every
read is scoped by ``user_id``: another user's item or thread is not found, which is no root or no consent. A gap in
the chain, a chain deeper than the limit, or items with different roots is no root."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from roost.computer_use.text_source import your_messages
from roost.config import Config
from roost.constants import MAX_HANDOFF_DEPTH
from roost.routine_review.constants import CHAIN_CONSENT_CHARS, CHAIN_CONSENT_MESSAGES
from roost.routine_review.models import SkipSource
from roost.routine_review.reads import RoutineConsent, RoutineReads
from roost.routines.runs import RoutineRunStore
from roost.talk.store import TalkStore
from roost.work.models import WorkItem, WorkKind
from roost.work.queue import WorkQueue

CHAT_THREAD = "chat"
ROOM_THREAD = "room"


@dataclass(frozen=True)
class ChainRoot:
    item: WorkItem
    source: SkipSource               # "handoff" or "room": where a skip from this chain came from
    routine_id: str | None           # a routine root's routine (A4, A7)
    chat_thread_id: str | None       # your chat or the room whose words are the consent and get a skip's line


async def _root_of(queue: WorkQueue, user_id: str, item: WorkItem) -> WorkItem | None:
    found = item
    for _ in range(MAX_HANDOFF_DEPTH):
        if found.parent_item_id is None:
            return found
        parent = await queue.get(user_id, found.parent_item_id)
        if parent is None:
            return None                  # a gap (or another user's item): no root
        found = parent
    return found if found.parent_item_id is None else None


async def chain_root(queue: WorkQueue, user_id: str, items: Sequence[WorkItem]) -> WorkItem | None:
    """The one item with no parent that every claimed item's chain reaches, or ``None``."""
    roots = [await _root_of(queue, user_id, item) for item in items]
    if not roots or any(root is None for root in roots):
        return None
    first = roots[0]
    return first if all(root is not None and root.id == first.id for root in roots) else None


class ChainReads:
    def __init__(self, queue: WorkQueue, runs: RoutineRunStore, routine_reads: RoutineReads, talk: TalkStore,
                 config: Config) -> None:
        self._queue = queue
        self._runs = runs
        self._routine_reads = routine_reads
        self._talk = talk
        self._config = config

    async def root(self, user_id: str, items: Sequence[WorkItem]) -> ChainRoot | None:
        """The chain's root and what it means for consent and a skip's place, or ``None`` with no root."""
        item = await chain_root(self._queue, user_id, items)
        if item is None:
            return None
        if item.kind is WorkKind.ROUTINE:
            run = await self._runs.for_item(user_id, item.id)
            return ChainRoot(item, "handoff", run.routine_id if run is not None else None, None)
        thread = await self._talk.get_thread(user_id, item.thread_id)
        kind = thread.kind if thread is not None else None
        if item.kind is WorkKind.ROOM_POST or kind == ROOM_THREAD:
            return ChainRoot(item, "room", None, item.thread_id if kind == ROOM_THREAD else None)
        return ChainRoot(item, "handoff", None, item.thread_id if kind == CHAT_THREAD else None)

    async def consent(self, user_id: str, root: ChainRoot) -> RoutineConsent | None:
        """A routine root's page, or your newest own words in the root's chat or room; ``None`` when there are none."""
        if root.item.kind is WorkKind.ROUTINE:
            if root.routine_id is None:
                return None
            return await self._routine_reads.page(user_id, root.routine_id)
        if root.chat_thread_id is None or root.item.message_id is None:
            return None              # no chat of yours, or no message where the chain began: no consent (D3)
        words = await your_messages(self._config, user_id, root.chat_thread_id, limit=CHAIN_CONSENT_MESSAGES,
                                    up_to_message_id=root.item.message_id)
        if not words or any(len(word) > CHAIN_CONSENT_CHARS for word in words):
            return None              # never a cut message as consent: no consent (D3)
        return RoutineConsent("", (), (), skips_today=0, consent_kind="owner", owner_words=words)
