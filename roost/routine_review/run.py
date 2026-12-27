"""The tool runner's side of the routine reviewer: the page a ``routine_review`` verdict reads, and the skip a
``routine_skipped`` verdict leaves.

``routine_page`` puts together what the reviewer may see: the owner's words (``RoutineReads``), the step the Ask card
would show (built by the tool runner on the card's own prepare, preview and ``with_rows`` path) and the record's own
stored title (ruling Q3), read through the domain's ``target_title`` with the run's ``user_id``; a step tool names
its task. ``keep_skip`` stores at most ``ROUTINE_SKIPS_PER_RUN_MAX`` skips per run; past that, or with no step to
keep, the bot gets D3's plain refusal (an act: ``NEEDS_YOUR_OK_TEXT``, A8) and nothing is stored. ``act_page`` is
an act's page (step 3): the routine's words and the act's own Ask card step, built by ``ComputerUse``."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping

from roost.approvals.models import PendingCall
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.auto_review.constants import AUTO_REVIEW_MARK
from roost.events.hub import EventHub
from roost.routine_review.constants import ROUTINE_SKIPS_PER_RUN_MAX
from roost.routine_review.guard import ROUTINE_SKIPPED_TEXT, RoutinePage
from roost.routine_review.models import ROUTINE_SOURCE, RoutineSkip, SkipSource, skip_out
from roost.routine_review.reads import RoutineConsent, RoutineReads, with_run_skips
from roost.routine_review.store import RoutineReviewStore
from roost.talk.domain_tools import DomainTools, RecordContext
from roost.talk.verdict import TAINTED_CHANGE_TEXT, Verdict

if TYPE_CHECKING:
    from roost.routine_review.chain import ChainReads
    from roost.routine_review.notes import SkipNotes

REFUSED_PREFIX = "Refused"   # how every record handler's own refusal starts (roost/talk/team_steps.py reads it too)

logger = logging.getLogger(__name__)

# A step tool's record is its task: its title is read as the task's (Q3).
_TITLE_VIA: Mapping[str, str] = MappingProxyType({
    "update_step": "update_task", "delete_step": "update_task", "move_step": "update_task",
})


@dataclass(frozen=True)
class RoutineReviewKit:
    """Wired once per app: where the reviewer reads the owner's words, and where skips are kept (None: not kept)."""
    reads: RoutineReads
    store: RoutineReviewStore | None = None
    chains: "ChainReads | None" = None   # step 5: a handoff or room run's consent at its root (None: no chain review)
    notes: "SkipNotes | None" = None     # step 5: a chain skip's line in your chat or room (None: no line)


@dataclass(frozen=True)
class CallDone:
    """One call's result for the bot, the fixed mark its step line wears ("" for none), and for the skip streak
    whether the reviewer skipped it or a change or act really ran (``roost/routine_review/streak.py``)."""
    text: str
    mark: str = ""
    skipped: bool = False
    ran: bool = False


_MARKED_REASONS: frozenset[str] = frozenset({"routine_review", "owner_chat_review", "agreed_work"})


def ran_mark(verdict: Verdict, text: str) -> str:
    """The step line's mark of a change the routine reviewer, or a step the owner-chat reviewer, let run and its
    handler carried out (a handler's own refusal, "Refused: …", ran nothing, so it wears no mark)."""
    ran = verdict.decision == "do" and not text.startswith(REFUSED_PREFIX)
    return AUTO_REVIEW_MARK if ran and verdict.reason in _MARKED_REASONS else ""


async def record_title(domain: DomainTools | None, name: str, arguments: Mapping[str, Any],
                       ctx: RecordContext) -> str:
    """The stored title of the record a change names, or "" (no handler, no single record, a bad argument)."""
    if domain is None:
        return ""
    via = _TITLE_VIA.get(name)
    tool, args = (via, {"task": arguments.get("task")}) if via is not None else (name, dict(arguments))
    if not domain.handles(tool):
        return ""
    return await domain.target_title(tool, args, ctx) or ""


async def routine_page(kit: RoutineReviewKit, domain: DomainTools | None, routine_id: str, name: str,
                       arguments: Mapping[str, Any], ctx: RecordContext,
                       step: Callable[[], Awaitable[PendingCall | str]]) -> RoutinePage | None:
    """The reviewer's page for one change, or ``None`` when the card's step can't be built or the routine is gone."""
    async def consent() -> RoutineConsent | None:
        return await with_run_skips(await kit.reads.page(ctx.user_id, routine_id), kit.store, ctx.user_id, ctx.run_id)
    return await consent_page(consent, domain, name, arguments, ctx, step)


async def consent_page(consent_of: Callable[[], Awaitable[RoutineConsent | None]], domain: DomainTools | None,
                       name: str, arguments: Mapping[str, Any], ctx: RecordContext,
                       step: Callable[[], Awaitable[PendingCall | str]]) -> RoutinePage | None:
    """The reviewer's page for one change from any consent (a routine's, or a chain's root): ``None`` when the card's
    step can't be built or there is no consent."""
    built = await step()
    if isinstance(built, str):
        return None
    consent = await consent_of()
    if consent is None:
        return None
    record = await record_title(domain, name, arguments, ctx)
    return RoutinePage(consent.instructions, consent.allowances, consent.answers, built, record=record,
                       skips_today=consent.skips_today, consent_kind=consent.consent_kind,
                       owner_words=consent.owner_words, skips_run=consent.skips_run)


def act_page(consent: RoutineConsent, step: PendingCall) -> RoutinePage:
    """The reviewer's page for one act: the owner's words for the routine and the act's own Ask card step (its frozen
    resolution, the boxes the run typed and the crop); an act has no stored record title."""
    return RoutinePage(consent.instructions, consent.allowances, consent.answers, step,
                       skips_today=consent.skips_today, skips_run=consent.skips_run)


def _not_kept(step: PendingCall | None) -> str:
    """What the bot reads when nothing was kept: an act needs the owner's OK (A8), a change gets D3's refusal."""
    return NEEDS_YOUR_OK_TEXT if step is not None and step.act is not None else TAINTED_CHANGE_TEXT


async def _publish_skip(events: EventHub | None, user_id: str, skip: RoutineSkip) -> None:
    """Tell the owner's open pages about a new skip (My turn shows it live); with no hub wired, nothing is sent.
    A publish that fails never undoes the stored skip; only the exception's type is logged."""
    if events is None:
        return
    try:
        await events.publish(user_id, {"type": "routine_skip", "skip": skip_out(skip).model_dump(mode="json")})
    except Exception as exc:
        logger.warning("Publishing a routine skip failed for bot %s: %s", skip.bot_id, type(exc).__name__)


async def keep_skip(kit: RoutineReviewKit | None, verdict: Verdict, ctx: RecordContext, routine_id: str | None,
                    *, events: EventHub | None = None, source: SkipSource = ROUTINE_SOURCE,
                    chat_thread_id: str | None = None) -> str:
    """Keep a ``routine_skipped`` call for the owner and return what the bot reads: the skipped text only when the
    skip was stored (then published as a ``routine_skip`` frame on ``events``); with nothing kept (no store, no
    step, the cap, a store error) D3's plain refusal, or for an act ``NEEDS_YOUR_OK_TEXT`` (A8). A chain's skip
    (step 5) says its ``source`` and the ``chat_thread_id`` its ``skip_note`` line is posted in (``notes.py``); its
    ``routine_id`` may be None."""
    fallback = _not_kept(verdict.step)
    if kit is None or kit.store is None or verdict.step is None or ctx.run_id is None or ctx.thread_id is None:
        return fallback
    try:
        if await kit.store.count_for_run(ctx.user_id, ctx.run_id) >= ROUTINE_SKIPS_PER_RUN_MAX:
            return fallback
        skip = await kit.store.add_skip(ctx.user_id, bot_id=ctx.bot_id, routine_id=routine_id, run_id=ctx.run_id,
                                        thread_id=ctx.thread_id, step=verdict.step, source=source,
                                        chat_thread_id=chat_thread_id)
    except Exception as exc:     # a skip that can't be kept never stops the run; its text is never logged
        logger.warning("Keeping a routine skip failed for bot %s: %s", ctx.bot_id, type(exc).__name__)
        return fallback
    await _publish_skip(events, ctx.user_id, skip)
    if kit.notes is not None:       # a chain skip's line where your words started it (A4); a routine's has none
        await kit.notes.post(events, skip)
    return verdict.text or ROUTINE_SKIPPED_TEXT
