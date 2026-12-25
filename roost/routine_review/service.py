"""``RoutineReviewService``: Do it · Always for this routine · Dismiss on a skipped routine change or click.

Do it runs exactly the skip's stored ``PendingCall`` through ``ApprovedCalls`` with the reason ``skip_done`` (ruling
Q5: the one way a tainted ``write_change`` runs from a skip), never anything a model says again. The skip is claimed
``done`` by the store's guarded update before the call runs, so two clicks never run it twice; a call that did not
run turns it ``failed``. Always for this routine stores an allowance in Roost's own words (``allowance_words``) and
then does Do it; the allowance stands even if the call fails. A skip whose stored call can't be read is never run.
Every change publishes a ``routine_skip`` event.

A skipped click or key (step 3) runs the same way: ``ApprovedCalls`` re-runs its frozen act on a fresh resolution of
the page (the same control, the same typed text, or nothing), and its Always is "send on <site>" (R3.3). A re-run
that finds the page moved on ends ``failed``, and the re-run's own words ride back as ``SkipDone.text``. Always is
refused (``SkipNoAlways``) on a skip that is not a routine's own (A6).

Final review (2026-11-26): a skipped Send that would also send text no card showed (``drafts_cut``) never runs from
its skip (``SkipNotShown``, 409; its wire form says ``can_do: false``), and Always on a routine that already holds
``ROUTINE_ALLOWANCES_PER_ROUTINE_MAX`` allowances is refused before the skip is claimed (``SkipAllowancesFull``, 409),
unless it only replaces one of the same kind."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from roost.approvals.executor import ApprovedCalls
from roost.events.hub import EventHub
from roost.constants import CU_ACT_TOOLS
from roost.routine_review.act_rules import PRESS, REVIEWED_ACTIONS, act_kind_of
from roost.computer_use.fence import site_of
from roost.routine_review.constants import ACT_TOOL_PREFIX, ROUTINE_ALLOWANCES_PER_ROUTINE_MAX
from roost.routine_review.models import Allowance, RoutineSkip, may_allow, skip_as_card, skip_out
from roost.privacy.constants import EXIT_TOOLS
from roost.routine_review.rules import ROUTINE_REVIEW_TOOLS, ROUTINE_SKIP_ONLY_TOOLS
from roost.routine_review.skip_only import prepared_skip_only
from roost.routine_review.run import REFUSED_PREFIX
from roost.routine_review.store import RoutineReviewStore
from roost.routines.store import RoutineStore

logger = logging.getLogger(__name__)

SKIP_CLOSED_TEXT = "This skipped change was already handled."
SKIP_UNREADABLE_TEXT = "This skipped change can't be run: Roost couldn't read what it was. Dismiss it instead."
SKIP_NO_ALWAYS_TEXT = "Always is only for a routine's own skipped change. Use Do it or Dismiss."
SKIP_NOT_SHOWN_TEXT = ("This click would also send text Roost couldn't show you, so it can't run from here. "
                       "Dismiss it, or ask the bot to send it in your chat.")
SKIP_ALLOWANCES_FULL_TEXT = (f"This routine already has {ROUTINE_ALLOWANCES_PER_ROUTINE_MAX} allowances. Remove one in "
                             "the routine's editor, then try Always again, or use Do it.")


class SkipClosed(Exception):
    """The skip was done, failed or dismissed already: the route answers 409."""


class SkipUnreadable(Exception):
    """The skip's stored call could not be read: nothing runs, the route answers 422."""


class SkipNoAlways(Exception):
    """Always on a skip that is not a routine's own (a handoff or room skip): the route answers 409."""


class SkipNotShown(Exception):
    """A skipped Send that would also send text no card showed (``drafts_cut``): never run, the route answers 409."""


class SkipAllowancesFull(Exception):
    """Always on a routine with no room for another allowance: nothing is claimed, the route answers 409."""


@dataclass(frozen=True)
class SkipDone:
    """A Do it's result: the skip as it ended (``done`` or ``failed``) and the run's own words (why it failed)."""
    skip: RoutineSkip
    text: str


def runnable(skip: RoutineSkip) -> bool:
    """The stored call was read back whole: the same tool, and either a record change the reviewer judges with its
    arguments, or a click or key with its frozen act and its site that sends nothing a card didn't show, or a web
    search or page the reviewer kept because it carried a private name (the executor decides what of it runs), or a
    Trash, Send or Share kept with its prepared card step (rows and the stored ids, bytes or file)."""
    step = skip.step
    if step.tool != skip.tool or step.drafts_cut:
        return False
    if step.act is not None or step.tool in CU_ACT_TOOLS:
        return (step.tool in CU_ACT_TOOLS and step.act is not None and bool(skip.act_host)
                and act_kind_of(step) in REVIEWED_ACTIONS)   # only a reviewed action ever re-runs from a skip
    if step.private_exit:   # private names (task 7): a web search or page that carried a private name
        return bool(step.arguments) and step.tool in EXIT_TOOLS
    if step.tool in ROUTINE_SKIP_ONLY_TOOLS:   # Trash, Send, Share: only the prepared card step ever runs
        return prepared_skip_only(step)
    return bool(step.arguments) and step.tool in ROUTINE_REVIEW_TOOLS


def allowance_key(skip: RoutineSkip) -> tuple[str, str | None] | None:
    """What Always stores: a record skip's tool, or "act:<action>" on the act's site; None when it can't be read."""
    if skip.step.act is None:
        return skip.tool, None
    action = act_kind_of(skip.step)
    if action not in REVIEWED_ACTIONS or action == PRESS or not skip.act_host:
        return None
    return ACT_TOOL_PREFIX + action, skip.act_host


class RoutineReviewService:
    def __init__(self, store: RoutineReviewStore, executor: ApprovedCalls, events: EventHub,
                 routines: RoutineStore) -> None:
        self._store = store
        self._executor = executor
        self._events = events
        self._routines = routines

    async def do(self, user_id: str, skip_id: str) -> SkipDone | None:
        """Run the stored call. ``None`` when the skip is not this user's; ``SkipClosed``, ``SkipUnreadable``."""
        skip = await self._open(user_id, skip_id)
        return None if skip is None else await self._execute(user_id, skip, await self._claim(user_id, skip))

    async def allow_and_do(self, user_id: str, skip_id: str) -> tuple[Allowance, SkipDone] | None:
        """Claim the skip, allow this kind of change (or this act on this site) for its routine, then run it: the
        allowance is stored only when this click won, and stands even if the call then fails. ``None`` when either
        is not this user's; ``SkipNoAlways`` on a skip that is not a routine's own."""
        skip = await self._open(user_id, skip_id)
        if skip is None:
            return None
        if not may_allow(skip):
            raise SkipNoAlways(skip_id)
        key = allowance_key(skip)
        if key is None:
            raise SkipUnreadable(skip_id)
        await self._room_for(user_id, skip, key)
        claimed = await self._claim(user_id, skip)
        allowance = await self._allow(user_id, skip, claimed, key)
        if allowance is None:
            return None
        await self._events.publish(user_id, {"type": "routines_changed", "bot_id": skip.bot_id})
        return allowance, await self._execute(user_id, skip, claimed)

    async def dismiss(self, user_id: str, skip_id: str) -> RoutineSkip | None:
        closed = await self._store.close_skip(user_id, skip_id, "dismissed")
        if closed is None:
            await self._raise_if_closed(user_id, skip_id)
            return None
        await self._publish(user_id, closed)
        return closed

    async def list_open(self, user_id: str, bot_ids: tuple[str, ...] | None = None) -> tuple[RoutineSkip, ...]:
        return await self._store.open_skips(user_id, bot_ids=bot_ids)

    async def routine_names(self, user_id: str, skips: tuple[RoutineSkip, ...]) -> dict[str, str]:
        """Each skip's routine name by routine id, in one read (a routine deleted since reads as ""). A chain skip
        with no routine has no entry."""
        ids = tuple(dict.fromkeys(skip.routine_id for skip in skips if skip.routine_id is not None))
        found = {routine.id: routine.name for routine in await self._routines.get_many(user_id, ids)}
        return {routine_id: found.get(routine_id, "") for routine_id in ids}

    async def by_ids(self, user_id: str, ids: tuple[str, ...]) -> tuple[RoutineSkip, ...]:
        """This user's skips among ``ids``, in that order; an unknown or another user's id is left out."""
        return await self._store.get_skips(user_id, tuple(dict.fromkeys(ids)))

    async def allowances(self, user_id: str, routine_id: str) -> tuple[Allowance, ...]:
        return await self._store.live_allowances(user_id, routine_id)

    async def revoke(self, user_id: str, routine_id: str, allowance_id: str) -> bool:
        return await self._store.revoke_allowance(user_id, routine_id, allowance_id)

    async def _room_for(self, user_id: str, skip: RoutineSkip, key: tuple[str, str | None]) -> None:
        """``SkipAllowancesFull`` when the routine holds the most allowances and this one would not replace one."""
        if skip.routine_id is None:
            return
        live = await self._store.live_allowances(user_id, skip.routine_id)
        tool, host = key
        site = None if host is None else (site_of(host) or None)
        if len(live) >= ROUTINE_ALLOWANCES_PER_ROUTINE_MAX and not any(
                (a.tool, a.host) == (tool, site) for a in live):
            raise SkipAllowancesFull(skip.id)

    async def _open(self, user_id: str, skip_id: str) -> RoutineSkip | None:
        skip = await self._store.get_skip(user_id, skip_id)
        if skip is None:
            return None
        if skip.state != "open":
            raise SkipClosed(skip_id)
        if skip.step.drafts_cut:
            raise SkipNotShown(skip_id)
        if not runnable(skip):
            logger.warning("A routine skip of bot %s is unreadable; it was not run", skip.bot_id)
            raise SkipUnreadable(skip_id)
        return skip

    async def _claim(self, user_id: str, skip: RoutineSkip) -> RoutineSkip:
        """The guarded open -> done update: the first click wins, any other gets ``SkipClosed``."""
        claimed = await self._store.close_skip(user_id, skip.id, "done")
        if claimed is None:
            raise SkipClosed(skip.id)
        return claimed

    async def _allow(self, user_id: str, skip: RoutineSkip, claimed: RoutineSkip,
                     key: tuple[str, str | None]) -> Allowance | None:
        """Store the claimed skip's allowance (``key``: the tool, and an act's site). A routine that is gone (``None``)
        or a write that raises turns the skip ``failed``, since nothing ran; the exception is logged by type only and
        raised again."""
        if skip.routine_id is None:     # may_allow refuses this before the claim; never store an allowance for it
            await self._store.mark_failed(user_id, skip.id)
            return None
        tool, host = key
        try:
            return await self._store.add_allowance(user_id, skip.routine_id, tool, host=host)
        except LookupError:
            await self._store.mark_failed(user_id, skip.id)   # the routine is gone: nothing runs
            return None
        except Exception as exc:
            logger.warning("Allowing a routine skip of bot %s failed: %s", skip.bot_id, type(exc).__name__)
            await self._publish(user_id, await self._store.mark_failed(user_id, skip.id) or claimed)
            raise

    async def _execute(self, user_id: str, skip: RoutineSkip, claimed: RoutineSkip) -> SkipDone:
        """Run the claimed skip's stored call (an act re-runs on the same control or not at all); anything but a
        clean run turns it ``failed``. An exception (an audit row that can't be written, say) is logged by type only
        and raised again."""
        try:
            outcome = await self._executor.run(user_id, skip_as_card(skip), skip.step, reason="skip_done")
        except Exception as exc:
            logger.warning("Running a routine skip of bot %s failed: %s", skip.bot_id, type(exc).__name__)
            await self._publish(user_id, await self._store.mark_failed(user_id, skip.id) or claimed)
            raise
        ran = outcome.ok and not outcome.text.startswith(REFUSED_PREFIX)   # a handler's own refusal ran nothing
        closed = claimed if ran else (await self._store.mark_failed(user_id, skip.id) or claimed)
        await self._publish(user_id, closed)
        return SkipDone(closed, outcome.text)

    async def _raise_if_closed(self, user_id: str, skip_id: str) -> None:
        if await self._store.get_skip(user_id, skip_id) is not None:
            raise SkipClosed(skip_id)

    async def _publish(self, user_id: str, skip: RoutineSkip) -> None:
        await self._events.publish(user_id, {"type": "routine_skip", "skip": skip_out(skip).model_dump(mode="json")})
