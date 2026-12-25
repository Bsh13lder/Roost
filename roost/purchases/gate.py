"""The purchase verdict (pure; owner, 2026-12-10: buy on your word). Fixed rules only, never a model: the site and
the amount Roost read decide, so the limit can't be talked around.

Only in a run of your own chat that can show a card, in Auto-edit with the On websites pill off Ask me first, and
only for a committing click or key that is a purchase (``rules.is_purchase``: never card money, never a bid):

1. what your Allow on a Purchase card still covers on this site is at least the amount → ``purchase_allowed`` (your
   Allow was the consent: no words check);
2. the amount is read and at or under your spend limit, and no purchase went out on your word in this run yet
   (``ApprovalState.bought_on_word``: one "buy" message buys once) → ``buy_on_word`` (the gate then has the bot's
   own model confirm that your newest own messages ask for it, ``OwnerWordsGuard.confirm_purchase``);
3. anything else (over the limit, a limit of 0, an amount Roost can't read, a second purchase on your word in one
   run) → the Purchase card.

Everywhere else it answers None and the gate judges as before."""

from __future__ import annotations

from typing import Final, Iterable

from roost.approvals.models import FloorKind
from roost.computer_use.fence import site_of
from roost.computer_use.models import ActResolution
from roost.purchases.models import PurchaseAllowance
from roost.purchases.rules import is_purchase, purchase_amount
from roost.talk.owner_chat import owner_chat_run
from roost.talk.verdict import GateContext, Verdict

BUY_ON_WORD_REASON: Final = "buy_on_word"
PURCHASE_ALLOWED_REASON: Final = "purchase_allowed"
PURCHASE_REASONS: Final = frozenset({BUY_ON_WORD_REASON, PURCHASE_ALLOWED_REASON})
_COMMIT: Final = "commit_click"
_FREE_MODE: Final = "auto_edit"
_BROWSING_TOPIC: Final = "browsing"


def covering(purchases: Iterable[PurchaseAllowance], host: str, amount: float) -> PurchaseAllowance | None:
    """The first allowance for ``host``'s site with at least ``amount`` left (``www.`` or not is one site)."""
    site = site_of(host)
    if not site or amount <= 0:
        return None
    return next((allowance for allowance in purchases
                 if site_of(allowance.host) == site and amount <= allowance.remaining), None)


def _judged_here(ctx: GateContext, r: ActResolution, kind: FloorKind) -> bool:
    if kind != _COMMIT or not owner_chat_run(ctx) or r.space != "page" or not is_purchase(r):
        return False
    state = ctx.approval
    return state is not None and state.mode == _FREE_MODE and _BROWSING_TOPIC not in state.ask_topics


def purchase_verdict(ctx: GateContext, r: ActResolution, kind: FloorKind) -> Verdict | None:
    """The verdict for a purchase in your own chat, or None when this is not one the spend limit judges."""
    if not _judged_here(ctx, r, kind) or ctx.approval is None or r.target is None:
        return None
    amount = purchase_amount(r.target, r.tool)
    if amount is not None and amount > 0 and not r.target.cross_origin_frame:
        if covering(ctx.approval.purchases, r.host, amount) is not None:
            return Verdict("do", PURCHASE_ALLOWED_REASON)
        if amount <= ctx.approval.spend_limit and not ctx.approval.bought_on_word:
            return Verdict("do", BUY_ON_WORD_REASON)
    return Verdict("ask", "hard_floor")
