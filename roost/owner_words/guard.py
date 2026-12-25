"""``OwnerWordsGuard``: what the gate does with an ``owner_words`` verdict before the act runs (W2).

The pure judge only saw that the act carries a quote that checked out as yours and is of a kind your words may
cover; the guard asks the bot's own model whether the words really ask for this act. Any "no" or error is the hard-floor ask (a
never where no card can open), so your words can only ever skip a card, never widen what a bot may do.

Buy on your word (owner, 2026-12-10): ``confirm_purchase`` does the same for a ``buy_on_word`` verdict, a purchase
the fixed rules found at or under your spend limit, with the purchase's own rules (``PURCHASE_SYSTEM``)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from roost.auto_review.constants import WHY_REVIEWER_ASK, WHY_REVIEWER_FAILED
from roost.computer_use.commit_words import commit_class
from roost.computer_use.models import ActResolution
from roost.computer_use.money_words import AMOUNT_TEXT, money_fact
from roost.llm.registry import check_model
from roost.llm.types import Model
from roost.owner_words.check import PURCHASE_ACTION, PURCHASE_SYSTEM, OwnerFacts, words_fit
from roost.purchases.rules import purchase_amount_text
from roost.standing.guard import floor_ask
from roost.talk.verdict import GateContext, Verdict


def owner_facts(act: ActResolution, arguments: Mapping[str, Any]) -> OwnerFacts:
    """The act as the page resolved it; the typed text is the one thing taken from the call (it is what types)."""
    target = act.target
    button = ""
    if target is not None:
        button = target.form_submit_text if act.tool == "press_key" else (target.text or target.visible_text)
    if act.tool == "type":
        typed = arguments.get("text")
        return OwnerFacts(act.owner_words, act.host, "type", button, typed if isinstance(typed, str) else "")
    action = commit_class(target) if act.tool == "click" else act.commit
    return OwnerFacts(act.owner_words, act.host, action, button, None, money=money_fact(target))


def purchase_facts(act: ActResolution) -> OwnerFacts:
    """A purchase as the page resolved it, with the amount the spend limit judged; nothing from the model's call."""
    target = act.target
    button, amount = "", ""
    if target is not None:
        button = target.form_submit_text if act.tool == "press_key" else (target.text or target.visible_text)
        amount = purchase_amount_text(target, act.tool)
    return OwnerFacts(act.owner_words, act.host, PURCHASE_ACTION, button, None,
                      money=AMOUNT_TEXT.format(amount=amount) if amount else "")


def purchase_unsure(ctx: GateContext, why: str) -> Verdict:
    """The Purchase card of a words check that did not let the purchase run, with the fixed key of why: the card
    then says the bot wasn't sure (``UNSURE_BUTTON_TEXT``), as a refused auto-review's does."""
    return replace(floor_ask(ctx), why=why)


class OwnerWordsGuard:
    def __init__(self, worker: Model) -> None:
        self._worker = worker

    async def confirm(self, verdict: Verdict, arguments: Mapping[str, Any], ctx: GateContext,
                      act: ActResolution | None) -> Verdict:
        """``verdict`` when the bot's own model says your words fit this act, else the hard-floor ask."""
        if act is None or not act.owner_words:
            return floor_ask(ctx)
        if not await words_fit(self._worker, owner_facts(act, arguments), model_id=check_model(ctx.check_model),
                               privacy=ctx.privacy):
            return floor_ask(ctx)
        return verdict

    async def confirm_purchase(self, verdict: Verdict, ctx: GateContext, act: ActResolution | None) -> Verdict:
        """Buy on your word: ``verdict`` when the bot's own model says your newest own words (W9: the newest message
        when the act carries no quote) ask to buy this on this site; anything but an exact ``fits`` is the card."""
        if act is None or act.target is None or not act.owner_words:
            return purchase_unsure(ctx, WHY_REVIEWER_FAILED)      # nothing of yours to judge it against
        if not await words_fit(self._worker, purchase_facts(act), model_id=check_model(ctx.check_model),
                               privacy=ctx.privacy, system=PURCHASE_SYSTEM):
            return purchase_unsure(ctx, WHY_REVIEWER_ASK)
        return verdict
