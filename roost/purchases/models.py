"""What a Purchase card's Allow leaves for the run that carries on. No imports from the rest of Roost: the approval
models build on this."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PurchaseAllowance:
    """One site and the amount still covered there (the card's Up to minus the click your Allow ran). ``up_to``
    is the card's Up to as you allowed it, kept only for the chat line of a later buy (None: not known)."""
    host: str
    remaining: float
    up_to: float | None = None
