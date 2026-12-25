"""``SpendLimitStore``: the account's spend limit, the most one purchase may cost on your word
(docs/plans/2026-12-10-roost-buy-on-your-word-design.md). A plain number: an account setting, not user content. No
row means ``SPEND_LIMIT_DEFAULT``; 0 means every purchase asks. Every query names ``user_id``."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from roost.config import Config
from roost.db.connection import db_session
from roost.purchases.constants import SPEND_LIMIT_DEFAULT, SPEND_LIMIT_MAX, SPEND_LIMIT_MIN


class SpendLimitInvalid(ValueError):
    """An amount the spend limit cannot be: not a finite number, below the lowest or above the highest."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def checked_limit(amount: float) -> float:
    """``amount`` as a spend limit, or ``SpendLimitInvalid``."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise SpendLimitInvalid("The spend limit must be a number.")
    value = float(amount)
    if not math.isfinite(value) or not SPEND_LIMIT_MIN <= value <= SPEND_LIMIT_MAX:
        raise SpendLimitInvalid(f"The spend limit must be between {SPEND_LIMIT_MIN:g} and {SPEND_LIMIT_MAX:g}.")
    return value


class SpendLimitStore:
    def __init__(self, config: Config) -> None:
        self._config = config

    async def get(self, user_id: str) -> float:
        async with db_session(self._config) as db:
            row = await (await db.execute("SELECT limit_amount FROM spend_settings WHERE user_id = ?",
                                          (user_id,))).fetchone()
        return float(row["limit_amount"]) if row else SPEND_LIMIT_DEFAULT

    async def set(self, user_id: str, amount: float) -> float:
        value = checked_limit(amount)
        async with db_session(self._config) as db:
            await db.execute(
                "INSERT INTO spend_settings (user_id, limit_amount, updated_at) VALUES (?,?,?)"
                " ON CONFLICT(user_id) DO UPDATE SET limit_amount = excluded.limit_amount,"
                " updated_at = excluded.updated_at",
                (user_id, value, _now()))
            await db.commit()
        return value
