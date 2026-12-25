"""The Purchase card (builder check 1): an Ask card whose one stored click or key is a purchase the spend limit
judges (``rules.is_purchase``). It shows the site, the amount Roost read as the page wrote it, and an editable
**Up to** prefilled with that amount; Allow runs the parked click as every Ask card's Yes does. A Pay card (card
money) is never one. Up to is checked here by fixed rules: at least the amount read, at most ``UP_TO_MAX_TIMES``
times the limit (with a limit of 0, that many times the amount read)."""

from __future__ import annotations

import math
from typing import Any

from roost.approvals.models import ApprovalCardOut, BadAnswer, PurchaseOut
from roost.purchases.constants import UP_TO_MAX_TIMES
from roost.purchases.texts import (
    UP_TO_ABOVE_MAX_TEXT, UP_TO_BELOW_AMOUNT_TEXT, UP_TO_NOT_A_NUMBER_TEXT, UP_TO_NOT_HERE_TEXT,
)

_UNREAD_LIMIT_FLOOR = 1.0     # an unread amount under a limit of 0: Up to is still capped (it carries nothing)


def _purchase_act(card: Any) -> Any:
    """The stored act of a Purchase card, or None. ``card`` is anything with ``kind`` and ``steps``."""
    from roost.computer_use.models import resolution_from_json      # here: the screen modules build on approvals
    from roost.constants import CU_ACT_TOOLS
    from roost.purchases.rules import is_purchase
    if card.kind != "ask" or len(card.steps) != 1:
        return None
    step = card.steps[0]
    if step.act is None or step.tool not in CU_ACT_TOOLS:
        return None
    try:
        act = resolution_from_json(step.act)
    except ValueError:
        return None
    return act if is_purchase(act) else None     # card money is never a purchase: the Pay card keeps it


def is_purchase_card(card: Any) -> bool:
    return _purchase_act(card) is not None


def purchase_host(card: Any) -> str:
    """The site the purchase was on when the card was made ("" when the card is no Purchase card)."""
    act = _purchase_act(card)
    return act.host if act is not None else ""


def card_amount(card: Any) -> float | None:
    """The amount Roost read for the card's purchase; None when unread or the card is no Purchase card."""
    from roost.purchases.rules import purchase_amount
    act = _purchase_act(card)
    return purchase_amount(act.target, act.tool) if act is not None else None


def purchase_out(card: Any) -> PurchaseOut | None:
    from roost.purchases.rules import purchase_amount, purchase_amount_text
    act = _purchase_act(card)
    if act is None:
        return None
    read = purchase_amount(act.target, act.tool)
    allowed = card.purchase_up_to if read is not None else None
    return PurchaseOut(host=act.host, amount=purchase_amount_text(act.target, act.tool),
                       up_to=allowed if allowed is not None else read, carries=not card.from_skip)


def in_run_log(out: ApprovalCardOut, routine_id: str | None) -> ApprovalCardOut:
    """``out`` as the card of a routine's run log (``routine_id``; None: a chat's card, unchanged but for the id):
    a routine's run never buys on an allowance, so its Purchase card offers no Up to."""
    purchase = out.purchase
    if routine_id is not None and purchase is not None:
        purchase = purchase.model_copy(update={"carries": False})
    return out.model_copy(update={"routine_id": routine_id, "purchase": purchase})


def checked_up_to(card: Any, up_to: object, limit: float) -> float:
    """``up_to`` as this card's Up to under the account's ``limit``, or ``BadAnswer`` (a plain sentence)."""
    act = _purchase_act(card)
    if act is None:
        raise BadAnswer(UP_TO_NOT_HERE_TEXT)
    if isinstance(up_to, bool) or not isinstance(up_to, (int, float)) or not math.isfinite(up_to) or up_to <= 0:
        raise BadAnswer(UP_TO_NOT_A_NUMBER_TEXT)
    value, amount = float(up_to), card_amount(card)
    if amount is not None and value < amount:
        raise BadAnswer(UP_TO_BELOW_AMOUNT_TEXT.format(amount=f"{amount:g}"))
    most = UP_TO_MAX_TIMES * max(limit, amount if amount is not None else _UNREAD_LIMIT_FLOOR)
    if value > most:
        raise BadAnswer(UP_TO_ABOVE_MAX_TEXT.format(most=most))
    return value


__all__ = ["PurchaseOut", "card_amount", "checked_up_to", "in_run_log", "is_purchase_card", "purchase_host",
           "purchase_out"]
