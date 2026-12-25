"""Where the tool runner's reviewer reads its page, and where a skip it keeps belongs (smart reviewer 2, step 5).

``review_source`` (moved from ``ToolRunner._routine_source``): a routine run reads its routine's page; a handoff or
room run reads the consent at the root of its chain (``roost/routine_review/chain.py``), through ``chain_root``, the
runner's one read of that root for the whole run; any other run has no source. ``skip_place`` says which routine,
source and chat a kept skip belongs to, from that same root."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from roost.approvals.models import PendingCall
from roost.llm.types import ToolCallRequested
from roost.routine_review.guard import RoutineSource
from roost.routine_review.chain import ChainRoot
from roost.routine_review.models import ROUTINE_SOURCE, SkipSource
from roost.routine_review.reads import RoutineConsent, with_run_skips
from roost.routine_review.run import RoutineReviewKit, consent_page, routine_page
from roost.talk.domain_tools import DomainTools, RecordContext

StepRead = Callable[[], Awaitable[PendingCall | str]]
RootRead = Callable[[], Awaitable[ChainRoot | None]]   # the run's chain root, read once and kept by the runner
CHAIN_FALLBACK_SOURCE: SkipSource = "handoff"   # a chain whose root can no longer be read: still not a routine's


@dataclass(frozen=True)
class SkipPlace:
    routine_id: str | None
    source: SkipSource = ROUTINE_SOURCE
    chat_thread_id: str | None = None


def review_source(kit: RoutineReviewKit | None, domain: DomainTools | None, *, routine_id: str,
                  chain_root: RootRead | None, call: ToolCallRequested, ctx: RecordContext,
                  step: StepRead) -> RoutineSource | None:
    """The reviewer's page for ``call``, read only when the gate asks for it; ``None`` outside a routine or chain."""
    if kit is None:
        return None
    if routine_id:
        return lambda: routine_page(kit, domain, routine_id, call.name, call.arguments, ctx, step)
    chains = kit.chains
    if chain_root is None or chains is None:
        return None
    read_root = chain_root

    async def consent() -> RoutineConsent | None:
        root = await read_root()
        found = None if root is None else await chains.consent(ctx.user_id, root)
        return await with_run_skips(found, kit.store, ctx.user_id, ctx.run_id)
    return lambda: consent_page(consent, domain, call.name, call.arguments, ctx, step)


async def skip_place(*, routine_id: str, chain_root: RootRead | None) -> SkipPlace:
    """A routine run's skip is its routine's; a chain's names its root's routine (if any), source and chat (A4)."""
    if routine_id or chain_root is None:
        return SkipPlace(routine_id or None)
    root = await chain_root()
    if root is None:
        return SkipPlace(None, CHAIN_FALLBACK_SOURCE)
    return SkipPlace(root.routine_id, root.source, root.chat_thread_id)
