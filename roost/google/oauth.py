"""``GoogleAuth``: signing in with Google (state and PKCE), the code exchange, who-am-i and revoke.

``start`` keeps one pending sign-in per fresh ``state`` (in memory, at most ``GOOGLE_PENDING_MAX``, the oldest
dropped, each good for ``GOOGLE_STATE_TTL_S``) with its PKCE verifier and the ticked boxes, and returns Google's
address. ``finish`` takes the state out first, so a second use (back button, reload) or an old one is
``SignInExpired``, never a second account. The callback carries no session cookie, so the state alone says whose
sign-in it is. Tokens and the app's second code are never logged: a failure logs Google's status and short error
code only."""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Awaitable, Callable
from urllib.parse import urlencode

from roost.constants import (
    GOOGLE_ACCOUNT_NAME_MAX,
    GOOGLE_AUTH_URL,
    GOOGLE_PENDING_MAX,
    GOOGLE_PKCE_VERIFIER_BYTES,
    GOOGLE_REVOKE_PATH,
    GOOGLE_SCOPE_DRIVE_FILE,
    GOOGLE_SCOPE_EMAIL,
    GOOGLE_SCOPE_GMAIL_MODIFY,
    GOOGLE_SCOPE_GMAIL_SEND,
    GOOGLE_SCOPE_OPENID,
    GOOGLE_STATE_BYTES,
    GOOGLE_STATE_TTL_S,
    GOOGLE_TOKEN_HOST,
    GOOGLE_TOKEN_PATH,
    GOOGLE_USERINFO_HOST,
    GOOGLE_USERINFO_PATH,
)
from roost.google.http import GoogleHttp, answer_json, error_code
from roost.google.models import GoogleAccount, GoogleApp, GoogleRefused, SignInExpired
from roost.google.store import GoogleStore

logger = logging.getLogger(__name__)

NO_APP = "Add your Google app's two codes first."
NO_BOX = "Choose Gmail, Drive or both first."
NO_ACCOUNT = "That Google account isn't in Roost any more."
FAILED = "Google didn't finish the sign-in. Try Add account again."
FAKE_CODE = "fake-consent-code"

MainBotOf = Callable[[str], Awaitable[str]]


@dataclass(frozen=True)
class _Pending:
    user_id: str
    verifier: str
    name: str | None
    scopes: tuple[str, ...]
    made_at: float


def scopes_for(*, gmail: bool, drive: bool) -> tuple[str, ...]:
    mail = (GOOGLE_SCOPE_GMAIL_MODIFY, GOOGLE_SCOPE_GMAIL_SEND) if gmail else ()
    files = (GOOGLE_SCOPE_DRIVE_FILE,) if drive else ()
    return (GOOGLE_SCOPE_OPENID, GOOGLE_SCOPE_EMAIL, *mail, *files)


def challenge_of(verifier: str) -> str:
    """The PKCE S256 challenge: base64url of SHA-256, no padding."""
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def default_name(email: str) -> str:
    """The address's part before ``@``, title-cased and cut to the name limit."""
    return email.split("@", 1)[0].strip().title()[:GOOGLE_ACCOUNT_NAME_MAX] or "Google"


def _check_name(name: str | None) -> str | None:
    if name is None or not name.strip():
        return None
    if len(name.strip()) > GOOGLE_ACCOUNT_NAME_MAX:
        raise GoogleRefused(f"Give the account a name of 1 to {GOOGLE_ACCOUNT_NAME_MAX} letters.")
    return name.strip()


class GoogleAuth:
    def __init__(self, store: GoogleStore, http: GoogleHttp, *, redirect_uri: str, main_bot: MainBotOf,
                 clock: Callable[[], float] = time.monotonic, fake_consent: bool = False) -> None:
        """``main_bot`` names the user's main bot, the one bot a new account is on for. ``fake_consent``
        (``ROOST_GOOGLE=fake`` only) skips Google's page: the address is the callback itself with a fake code."""
        self._store = store
        self._http = http
        self._redirect_uri = redirect_uri
        self._main_bot = main_bot
        self._clock = clock
        self._fake_consent = fake_consent
        self._pending: dict[str, _Pending] = {}

    @property
    def redirect_uri(self) -> str:
        return self._redirect_uri

    async def start(self, user_id: str, *, name: str | None, gmail: bool, drive: bool,
                    account_id: str | None = None) -> str:
        """Google's sign-in address. ``account_id`` signs an existing account in again (its address as the hint)."""
        app = await self._store.get_app(user_id)
        if app is None:
            raise GoogleRefused(NO_APP)
        if not (gmail or drive):
            raise GoogleRefused(NO_BOX)
        hint = await self._hint(user_id, account_id)
        verifier = secrets.token_urlsafe(GOOGLE_PKCE_VERIFIER_BYTES)
        state = secrets.token_urlsafe(GOOGLE_STATE_BYTES)
        scopes = scopes_for(gmail=gmail, drive=drive)
        self._keep(state, _Pending(user_id, verifier, _check_name(name), scopes, self._clock()))
        if self._fake_consent:
            return f"{self._redirect_uri}?{urlencode({'state': state, 'code': FAKE_CODE})}"
        return self._address(app, state, challenge_of(verifier), scopes, hint)

    async def _hint(self, user_id: str, account_id: str | None) -> str | None:
        if account_id is None:
            return None
        account = await self._store.account(user_id, account_id)
        if account is None:
            raise GoogleRefused(NO_ACCOUNT)
        return account.email

    def _keep(self, state: str, pending: _Pending) -> None:
        now = self._clock()
        alive = {k: p for k, p in self._pending.items() if now - p.made_at <= GOOGLE_STATE_TTL_S}
        kept = list(alive.items())[-(GOOGLE_PENDING_MAX - 1):] if GOOGLE_PENDING_MAX > 1 else []
        self._pending = {**dict(kept), state: pending}

    def _address(self, app: GoogleApp, state: str, challenge: str, scopes: tuple[str, ...],
                 hint: str | None) -> str:
        params = {
            "client_id": app.client_id, "redirect_uri": self._redirect_uri, "response_type": "code",
            "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent",
            "include_granted_scopes": "true", "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params if hint is None else {**params, 'login_hint': hint})}"

    def user_for(self, state: str) -> str | None:
        """Whose pending sign-in ``state`` is (None when unknown, used or too old), without using it up."""
        pending = self._pending.get(state)
        if pending is None or self._clock() - pending.made_at > GOOGLE_STATE_TTL_S:
            return None
        return pending.user_id

    def drop(self, state: str) -> None:
        """Forget a pending sign-in Google said no to."""
        self._pending = {k: p for k, p in self._pending.items() if k != state}

    def _take(self, state: str) -> _Pending:
        pending = self._pending.get(state)
        self.drop(state)
        if pending is None or self._clock() - pending.made_at > GOOGLE_STATE_TTL_S:
            raise SignInExpired()
        return pending

    async def finish(self, state: str, code: str) -> GoogleAccount:
        """Exchange Google's code, learn the address, and keep the account (one row per address)."""
        pending = self._take(state)
        app = await self._store.get_app(pending.user_id)
        if app is None:
            raise GoogleRefused(NO_APP)
        granted, refresh_token, access_token = await self._exchange(app, code, pending.verifier)
        granted = granted or pending.scopes
        email = await self._who(access_token)
        return await self._store.upsert_account(
            pending.user_id, email=email, name=pending.name or default_name(email), refresh_token=refresh_token,
            scopes=granted, main_bot_id=await self._main_bot(pending.user_id))

    async def _exchange(self, app: GoogleApp, code: str, verifier: str) -> tuple[tuple[str, ...], str, str]:
        response = await self._http.post_form(GOOGLE_TOKEN_HOST, GOOGLE_TOKEN_PATH, {
            "code": code, "client_id": app.client_id, "client_secret": app.client_secret,
            "redirect_uri": self._redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier,
        })
        body = answer_json(response)
        refresh, access = body.get("refresh_token"), body.get("access_token")
        if response.status_code != 200 or not isinstance(refresh, str) or not isinstance(access, str):
            logger.warning("Google refused a sign-in: status %s, %s", response.status_code, error_code(response))
            raise GoogleRefused(FAILED)
        scope = body.get("scope")
        granted = tuple(scope.split()) if isinstance(scope, str) and scope.strip() else ()
        return granted, refresh, access

    async def _who(self, access_token: str) -> str:
        response = await self._http.request("GET", GOOGLE_USERINFO_HOST, GOOGLE_USERINFO_PATH, token=access_token)
        body = answer_json(response)
        email = body.get("email")
        if response.status_code != 200 or not isinstance(email, str) or "@" not in email:
            logger.warning("Google's who-am-i failed: status %s, %s", response.status_code, error_code(response))
            raise GoogleRefused(FAILED)
        return email.strip()

    async def revoke(self, user_id: str, account_id: str) -> bool:
        """Ask Google to forget the account's sign-in. True when Google took it; a failure is logged, not raised."""
        token = await self._store.refresh_token_of(user_id, account_id)
        if token is None:
            return False
        try:
            response = await self._http.post_form(GOOGLE_TOKEN_HOST, GOOGLE_REVOKE_PATH, {"token": token})
        except GoogleRefused:
            return False
        if response.status_code != 200:
            logger.warning("Google didn't take a revoke: status %s, %s", response.status_code, error_code(response))
            return False
        return True
