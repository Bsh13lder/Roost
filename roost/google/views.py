"""How an account looks in an API answer: never a token, the scopes said as two plain switches."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from roost.constants import (
    GOOGLE_SCOPE_DRIVE_FILE,
    GOOGLE_SCOPE_GMAIL_MODIFY,
    GOOGLE_SIGNIN_REMIND_AFTER_DAYS,
    GOOGLE_TESTING_SIGNIN_DAYS,
)
from roost.google.models import GoogleAccount


def sign_in_again_in_days(account: GoogleAccount, now: datetime) -> int | None:
    """Days left before a "testing" app's 7-day sign-in ends, shown from day 5; None once it lasts or ended."""
    if account.lasting or account.state != "ok":
        return None
    try:
        age = (now - datetime.fromisoformat(account.signed_in_at)).days
    except ValueError:
        return None
    if age < GOOGLE_SIGNIN_REMIND_AFTER_DAYS:
        return None
    return max(0, GOOGLE_TESTING_SIGNIN_DAYS - age)


def client_id_hint(client_id: str) -> str:
    """The first code's project number only: enough to tell two apps apart."""
    return f"{client_id.split('-', 1)[0]}-…"


def account_out(account: GoogleAccount, now: datetime) -> dict[str, Any]:
    return {
        "id": account.id, "name": account.name, "email": account.email,
        "gmail": GOOGLE_SCOPE_GMAIL_MODIFY in account.scopes, "drive": GOOGLE_SCOPE_DRIVE_FILE in account.scopes,
        "bot_ids": list(account.bot_ids), "state": account.state,
        "sign_in_again_in_days": sign_in_again_in_days(account, now),
    }
