"""``AccessTokens``: an account's short-lived access token, kept in memory only.

A token is reused until ``GOOGLE_TOKEN_EARLY_S`` before Google's expiry, then refreshed with the sealed refresh
token (read only for that one request). Google's ``invalid_grant`` means the sign-in ended (revoked, or a
"testing" app's 7 days passed): the account is marked ``expired`` and every call raises ``NeedsSignIn`` without
asking Google again until the owner signs in again. The first refresh that works more than
``GOOGLE_TESTING_SIGNIN_DAYS`` after signing in proves the sign-in lasts, so the account is marked ``lasting``.
Nothing here logs a token or the app's second code: only Google's status and short error code."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from roost.constants import (
    GOOGLE_TESTING_SIGNIN_DAYS,
    GOOGLE_TOKEN_DEFAULT_LIFE_S,
    GOOGLE_TOKEN_EARLY_S,
    GOOGLE_TOKEN_HOST,
    GOOGLE_TOKEN_PATH,
)
from roost.google.http import GoogleHttp, answer_json, error_code
from roost.google.models import GoogleAccount, GoogleRefused, NeedsSignIn, NoSuchGoogleAccount
from roost.google.oauth import NO_APP
from roost.google.store import GoogleStore

logger = logging.getLogger(__name__)

NO_ANSWER = "Google didn't answer. Try again in a moment."
_SIGN_IN_ENDED = "invalid_grant"


@dataclass(frozen=True)
class _Kept:
    token: str = ""
    good_until: float = 0.0

    def __repr__(self) -> str:   # a stray log of the cache must never print a token
        return f"_Kept(good_until={self.good_until!r})"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _older_than_testing_days(signed_in_at: str, now: datetime) -> bool:
    try:
        when = datetime.fromisoformat(signed_in_at)
    except ValueError:
        return False
    return now - when > timedelta(days=GOOGLE_TESTING_SIGNIN_DAYS)


class AccessTokens:
    def __init__(self, store: GoogleStore, http: GoogleHttp, *, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._http = http
        self._clock = clock
        self._now = now
        self._kept: dict[str, _Kept] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def forget(self, account_id: str) -> None:
        self._kept = {k: v for k, v in self._kept.items() if k != account_id}

    async def token_for(self, user_id: str, account_id: str) -> str:
        """The account's access token, refreshed when it is near its end. ``NoSuchGoogleAccount`` for another
        user's or a missing account; ``NeedsSignIn`` once Google ended the sign-in."""
        lock = self._locks.setdefault(account_id, asyncio.Lock())
        async with lock:
            account = await self._store.account(user_id, account_id)
            if account is None:
                raise NoSuchGoogleAccount(account_id)
            if account.state == "expired":
                self.forget(account_id)
                raise NeedsSignIn(account.name)
            kept = self._kept.get(account_id)
            if kept is not None and self._clock() < kept.good_until:
                return kept.token
            return await self._refresh(user_id, account)

    async def _refresh(self, user_id: str, account: GoogleAccount) -> str:
        app = await self._store.get_app(user_id)
        refresh_token = await self._store.refresh_token_of(user_id, account.id)
        if app is None:
            raise GoogleRefused(NO_APP)
        if not refresh_token:
            raise NeedsSignIn(account.name)
        response = await self._http.post_form(GOOGLE_TOKEN_HOST, GOOGLE_TOKEN_PATH, {
            "client_id": app.client_id, "client_secret": app.client_secret, "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        })
        body = answer_json(response)
        access = body.get("access_token")
        if response.status_code != 200 or not isinstance(access, str):
            await self._refused(user_id, account, response.status_code, error_code(response))
        life = body.get("expires_in")
        seconds = life if isinstance(life, (int, float)) and life > 0 else GOOGLE_TOKEN_DEFAULT_LIFE_S
        self._kept = {**self._kept, account.id: _Kept(access, self._clock() + seconds - GOOGLE_TOKEN_EARLY_S)}
        if not account.lasting and _older_than_testing_days(account.signed_in_at, self._now()):
            await self._store.mark(user_id, account.id, lasting=True)
        return access

    async def _refused(self, user_id: str, account: GoogleAccount, status: int, code: str) -> None:
        logger.warning("Google refused a token refresh: status %s, %s", status, code)
        self.forget(account.id)
        if code == _SIGN_IN_ENDED:
            await self._store.mark(user_id, account.id, state="expired")
            raise NeedsSignIn(account.name)
        raise GoogleRefused(NO_ANSWER)
