"""``OwnerReviewGuard``: what the gate does with an ``owner_chat_review`` verdict before the step runs.

The pure judge only saw, in a run of your own chat, a call that would show an Ask card today and is one the reviewer
may judge (``roost/owner_review/rules.py``). The guard reads your newest own messages and the step the card would
show (through the tool runner's ``OwnerReviewSource``) and asks the bot's own model. A ``fits`` keeps the verdict and
carries that step, which is the only thing the tool runner may then run. Anything else (no source, no page, no words
of yours, a step that holds a secret, a "no", a tool call, a timeout, an error) is ``floor_ask``: the same Ask card
as today (never where no card can show). The reviewer can only skip a card, never widen what a bot may do."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Awaitable, Callable

from roost.approvals.floor import has_secret, mail_content
from roost.approvals.models import PendingCall
from roost.llm.registry import check_model
from roost.llm.types import Model
from roost.owner_review.check import OwnerActionFacts, action_fits
from roost.standing.guard import floor_ask
from roost.talk.verdict import GateContext, Verdict


@dataclass(frozen=True)
class OwnerReviewPage:
    """What the tool runner reads for one call: your newest own messages and the card's step."""
    words: tuple[str, ...]
    step: PendingCall


OwnerReviewSource = Callable[[], Awaitable[OwnerReviewPage | None]]


# A step at one of these floors keeps its card with no model call: a secret, or (a mail) an address you never gave.
_NEVER_REVIEWED_FLOORS = frozenset({"secret", "contact"})


def _secret(step: PendingCall) -> bool:
    """A step that holds a password, code or key, or a mail to an address you never gave, keeps its card, with no
    model call."""
    return step.floor in _NEVER_REVIEWED_FLOORS or has_secret(mail_content(step.tool, step.arguments))


def action_facts(page: OwnerReviewPage) -> OwnerActionFacts:
    step = page.step
    return OwnerActionFacts(page.words, step.tool, step.title, step.detail or "", step.rows)


class OwnerReviewGuard:
    def __init__(self, worker: Model) -> None:
        self._worker = worker

    async def confirm(self, verdict: Verdict, name: str, ctx: GateContext,
                      source: OwnerReviewSource | None) -> Verdict:
        """``verdict`` carrying the card's step when the bot's own model says your words ask for it, else the
        same Ask card as today."""
        page = await source() if source is not None else None
        if page is None or page.step.tool != name or _secret(page.step):
            return floor_ask(ctx)
        if not await action_fits(self._worker, action_facts(page), model_id=check_model(ctx.check_model),
                                 privacy=ctx.privacy):
            return floor_ask(ctx)
        return replace(verdict, step=page.step)
