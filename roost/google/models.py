"""Google's value types. ``GoogleAccount`` never carries a token; ``GoogleApp`` hides its secret in ``repr``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from roost.google.texts import SIGN_IN_AGAIN   # one sentence for Gmail and Drive


class GoogleRefused(ValueError):
    """A plain one-sentence refusal, safe to show."""


@dataclass(frozen=True)
class GoogleApp:
    client_id: str
    client_secret: str = field(repr=False)


@dataclass(frozen=True)
class GoogleAccount:
    id: str
    name: str
    email: str
    scopes: tuple[str, ...]
    bot_ids: tuple[str, ...]
    signed_in_at: str
    lasting: bool
    state: Literal["ok", "expired"]
    expired_told_at: str | None
    created_at: str


class SignInExpired(GoogleRefused):
    """The sign-in link was unknown, already used or too old."""

    def __init__(self) -> None:
        super().__init__("That sign-in link was already used or is too old. Try Add account again.")


class NeedsSignIn(GoogleRefused):
    """Google no longer takes this account's sign-in (``invalid_grant``)."""

    def __init__(self, account_name: str) -> None:
        super().__init__(SIGN_IN_AGAIN.format(name=account_name))
        self.account_name = account_name


class NoSuchGoogleAccount(LookupError):
    """No such account for this user (another user's id reads the same): a 404."""
