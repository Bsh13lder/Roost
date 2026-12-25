"""What your Allow on a Purchase card leaves for the run that carries on (builder checks 1 and 3; the pattern of
``roost/approvals/upload_hosts.py``).

A card's Allow runs outside any run; the run that carries on is the card's ``card_answer`` item. That run reads the
cards its own items answer: an approved Purchase card with an Up to and a read amount carries its site and what is
left, Up to minus the click your Allow ran. Nothing is carried when the click did not run (the card failed), when
the amount could not be read (Allow covers only that one click), or when nothing is left."""

from __future__ import annotations

from typing import Any, Iterable

from roost.approvals.models import CardState
from roost.approvals.upload_hosts import AnsweredCards
from roost.purchases.card import card_amount, purchase_host
from roost.purchases.models import PurchaseAllowance
from roost.work.models import WorkKind

__all__ = ["PurchaseAllowance", "approved_purchases"]


def _allowance(card: Any) -> PurchaseAllowance | None:
    if card is None or card.state is not CardState.APPROVED or card.purchase_up_to is None:
        return None
    amount = card_amount(card)            # None too when the card is no Purchase card
    if amount is None:
        return None
    up_to = float(card.purchase_up_to)
    remaining = up_to - amount
    return PurchaseAllowance(purchase_host(card), remaining, up_to) if remaining > 0 else None


async def approved_purchases(cards: AnsweredCards | None, user_id: str,
                             items: Iterable[Any]) -> tuple[PurchaseAllowance, ...]:
    """The allowances of the Purchase cards you allowed whose answers are among this run's ``card_answer`` items."""
    if cards is None:
        return ()
    found = [_allowance(await cards.card_for_answer(user_id, item.id))
             for item in items if item.kind is WorkKind.CARD_ANSWER]
    return tuple(allowance for allowance in found if allowance is not None)
