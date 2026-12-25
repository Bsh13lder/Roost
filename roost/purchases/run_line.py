"""A purchase that ran inside a run (owner, 2026-12-10: buy on your word): its chat line and the run's own count of
what your Allow on a Purchase card still covers.

``PurchaseRuns`` is a mixin of ``ComputerUse`` (``roost/computer_use/runner.py``), kept here so the runner stays
small. The gate judges every act against the run's own allowances (``_buy_ctx``): those the run began with
(``ApprovalState.purchases``), each lowered by the purchases it covered since. After a ``do`` whose reason is
``buy_on_word`` or ``purchase_allowed`` and whose click or key really went out (``_act_bought``):

- ``purchase_allowed`` lowers that site's remaining amount, so buys past the card's Up to ask again;
- ``buy_on_word`` leaves no allowance and is counted (``_bought_on_word``): one purchase on your word per run, so
  the next one in that run needs an allowance or parks on the Purchase card;
- one ``purchase_line`` is posted in the chat with the amount as the page wrote it: no purchase is silent.

An input that went out before the browser stopped answering may have bought: the allowance is lowered (never spent
twice), the line is still posted, and the error carries on; the bot is told to look.

A Purchase card's own Allow runs its stored click outside any run (``ScreenReruns``): ``post_card_purchase`` posts
that purchase's line, with the card's Up to, once the click went out."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any, Final

from roost.config import Config

from roost.computer_use.fence import site_of
from roost.computer_use.models import ActResolution
from roost.computer_use.texts import FOCUS_MOVED_TEXT, MOVED_TEXT
from roost.llm.types import ToolCallRequested
from roost.purchases.card import card_amount, is_purchase_card, purchase_host, purchase_out
from roost.purchases.gate import PURCHASE_ALLOWED_REASON, PURCHASE_REASONS, covering
from roost.purchases.models import PurchaseAllowance
from roost.purchases.rules import purchase_amount, purchase_amount_text
from roost.purchases.texts import (
    AMOUNT_NOT_SHOWN_TEXT, BOUGHT_ALLOWED_TEXT, BOUGHT_ON_WORD_TEXT, BOUGHT_UNREAD_TEXT, PURCHASE_LINE_KIND,
)
from roost.talk.notices import post_notice
from roost.talk.store import TalkStore
from roost.talk.verdict import GateContext, Verdict

__all__ = ["PURCHASE_LINE_KIND", "PurchaseRuns", "card_purchase_line", "lowered", "post_card_purchase",
           "purchase_line"]

logger = logging.getLogger(__name__)

_NOT_SENT: Final = (MOVED_TEXT, FOCUS_MOVED_TEXT)        # the act's sentences for a click or key that never went out
_NUMBER: Final = re.compile(r"\d[\d.,\s]*\d|\d")
Allowances = tuple[PurchaseAllowance, ...]


def lowered(purchases: Allowances, host: str, amount: float) -> tuple[Allowances, PurchaseAllowance | None]:
    """``purchases`` after a buy of ``amount`` on ``host`` and the allowance that covered it (the first that
    could, as the gate picks); an allowance with nothing left is dropped. Unchanged with None when none covers."""
    used = covering(purchases, host, amount)
    if used is None:
        return purchases, None
    at = next(i for i, allowance in enumerate(purchases) if allowance is used)
    left = replace(used, remaining=used.remaining - amount)
    return (*purchases[:at], *((left,) if left.remaining > 0 else ()), *purchases[at + 1:]), used


def _plain(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _like(amount_text: str, value: float) -> str:
    """``value`` written with the currency mark of ``amount_text`` ("$12" and 120 → "$120")."""
    if not _NUMBER.search(amount_text):
        return _plain(value)
    return _NUMBER.sub(lambda _: _plain(value), amount_text, count=1)


def purchase_line(host: str, amount_text: str, allowed: PurchaseAllowance | None) -> str:
    """The chat line of a purchase that ran: on your word (``allowed`` None), or under what your Allow covers."""
    amount = amount_text or AMOUNT_NOT_SHOWN_TEXT
    if allowed is None:
        return BOUGHT_ON_WORD_TEXT.format(host=site_of(host) or host, amount=amount)
    up_to = allowed.up_to if allowed.up_to is not None else allowed.remaining
    return BOUGHT_ALLOWED_TEXT.format(host=site_of(host) or host, amount=amount, up_to=_like(amount_text, up_to))


def card_purchase_line(card: Any) -> str | None:
    """The line of a Purchase card's allowed click: the amount the card showed and your Up to (the amount itself
    when you gave none); "you allowed it" when the amount could not be read. None when the card is no Purchase card."""
    shown = purchase_out(card) if is_purchase_card(card) else None
    if shown is None:
        return None
    host, amount = purchase_host(card), card_amount(card)
    if not shown.amount or amount is None:
        return BOUGHT_UNREAD_TEXT.format(host=site_of(host) or host)
    up_to = card.purchase_up_to if card.purchase_up_to is not None else amount
    return purchase_line(host, shown.amount, PurchaseAllowance(host, 0.0, up_to=float(up_to)))


async def _post(config: Config, events: Any, user_id: str, bot_id: str, thread_id: str | None, line: str,
                talk: Any = None) -> None:
    """One ``purchase_line`` in the chat. The purchase already ran, so a line that can't be posted is logged (by
    type) and the caller carries on."""
    if not thread_id:
        logger.warning("A purchase of bot %s ran with no chat: its line was not posted", bot_id)
        return
    try:
        await post_notice(talk or TalkStore(config), events, user_id, thread_id, line, kind=PURCHASE_LINE_KIND)
    except Exception as exc:  # noqa: BLE001 - the purchase stands; only its line failed
        logger.warning("The purchase line of bot %s was not posted: %s", bot_id, type(exc).__name__)


async def post_card_purchase(config: Config, events: Any, user_id: str, card: Any, *, talk: Any = None) -> None:
    """A Purchase card's Allow ran its click (the input went out): post that purchase's line under the card."""
    line = card_purchase_line(card)
    if line is not None:
        await _post(config, events, user_id, card.bot_id, card.thread_id, line, talk)


class PurchaseRuns:
    """Reads ``ComputerUse``'s own ``_run``, ``_events``, ``_input_sent`` and ``act``."""

    _allowances: Allowances | None = None        # this run's allowances once a purchase lowered them (None: the ctx's)

    _bought_on_word: bool = False                # a purchase of this run went out on your word (one per run)

    def _buy_ctx(self, ctx: GateContext) -> GateContext:
        """``ctx`` with the allowances as this run has spent them, and whether it already bought on your word."""
        state = ctx.approval
        if state is None or (self._allowances is None and not self._bought_on_word):
            return ctx
        purchases = state.purchases if self._allowances is None else self._allowances
        return replace(ctx, approval=replace(state, purchases=purchases,
                                             bought_on_word=state.bought_on_word or self._bought_on_word))

    def _count(self, verdict: Verdict, ctx: GateContext, r: ActResolution) -> PurchaseAllowance | None:
        """A purchase whose input went out: lower the allowance that covered it (returned as it was before), or
        note that this run bought on your word."""
        if verdict.reason == PURCHASE_ALLOWED_REASON:
            return self._spend(ctx, r)
        self._bought_on_word = True
        return None

    def _spend(self, ctx: GateContext, r: ActResolution) -> PurchaseAllowance | None:
        """Lower the allowance that covered this purchase; the allowance as it was before, or None."""
        state = self._buy_ctx(ctx).approval
        amount = purchase_amount(r.target, r.tool) if r.target is not None else None
        if state is None or amount is None:
            return None
        self._allowances, used = lowered(state.purchases, r.host, amount)
        return used

    async def _act_bought(self, verdict: Verdict, ctx: GateContext, r: ActResolution,
                          call: ToolCallRequested) -> str:
        """Do the act the gate allowed; when it was a purchase that went out, count it and post its line."""
        bought = verdict.reason in PURCHASE_REASONS
        try:
            text = await self.act(r, call)                      # type: ignore[attr-defined]
        except BaseException as exc:
            if bought and self._input_sent:                     # type: ignore[attr-defined]
                used = self._count(verdict, ctx, r)             # it may have bought: never covered twice
                if isinstance(exc, Exception):                  # never awaited while the run is being cancelled
                    await self._say_bought(r, used)             # ...and never silent
            raise
        if not bought or not self._input_sent or text in _NOT_SENT:   # type: ignore[attr-defined]
            return text
        await self._say_bought(r, self._count(verdict, ctx, r))
        return text

    async def _say_bought(self, r: ActResolution, used: PurchaseAllowance | None) -> None:
        run: Any = self._run                                    # type: ignore[attr-defined]
        line = purchase_line(r.host, purchase_amount_text(r.target, r.tool) if r.target is not None else "", used)
        await _post(run.config, self._events, run.user_id, run.bot_id, run.thread_id, line)   # type: ignore[attr-defined]
