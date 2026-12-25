"""``GoogleStore``: the user's Google app codes and accounts (schema v58).

Every text column is ``enc:v2`` under ``google_apps:<column>`` / ``google_accounts:<column>``; ``scopes`` and
``bot_ids`` are plaintext JSON lists. ``email_key`` is a keyed HMAC of the case-folded address. Every statement
names ``user_id``, so another user's row reads as none. The refresh token is read only by ``refresh_token_of``;
``GoogleAccount`` never carries it."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from uuid import uuid4

import aiosqlite

from roost.config import Config
from roost.constants import GOOGLE_ACCOUNT_NAME_MAX, GOOGLE_ACCOUNTS_PER_USER_MAX
from roost.crypto.encryption import decrypt_field, encrypt_field, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.google.models import GoogleAccount, GoogleApp, GoogleRefused

_KEY_LABEL = b"roost:google-email-key:v1"
_COLUMNS = ("id, user_id, name_sealed, email_sealed, scopes, bot_ids, signed_in_at, lasting, state, "
            "expired_told_at, created_at")
_UNSET = object()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _seal(value: str, dek: bytes, user_id: str, table: str, column: str) -> str:
    return encrypt_field(value, dek, user_aad(user_id, f"{table}:{column}"))


def _open(value: str, dek: bytes, user_id: str, table: str, column: str) -> str:
    return decrypt_field(value, dek, user_aad(user_id, f"{table}:{column}")) or ""


def email_key(dek: bytes, email: str) -> str:
    """The keyed fingerprint of an address, so one address is one row without storing it in the clear."""
    sub = hmac.new(dek, _KEY_LABEL, hashlib.sha256).digest()
    return hmac.new(sub, email.strip().casefold().encode("utf-8"), hashlib.sha256).hexdigest()


def _to_account(row: aiosqlite.Row, dek: bytes) -> GoogleAccount:
    uid = row["user_id"]
    return GoogleAccount(
        id=row["id"], name=_open(row["name_sealed"], dek, uid, "google_accounts", "name"),
        email=_open(row["email_sealed"], dek, uid, "google_accounts", "email"),
        scopes=tuple(json.loads(row["scopes"])), bot_ids=tuple(json.loads(row["bot_ids"])),
        signed_in_at=row["signed_in_at"], lasting=bool(row["lasting"]), state=row["state"],
        expired_told_at=row["expired_told_at"], created_at=row["created_at"],
    )


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned or len(cleaned) > GOOGLE_ACCOUNT_NAME_MAX:
        raise GoogleRefused(f"Give the account a name of 1 to {GOOGLE_ACCOUNT_NAME_MAX} letters.")
    return cleaned


class GoogleStore:
    def __init__(self, config: Config) -> None:
        self._config = config

    async def _dek(self, user_id: str) -> bytes:
        return await get_user_dek(self._config, user_id)

    async def get_app(self, user_id: str) -> GoogleApp | None:
        async with db_session(self._config) as db:
            row = await (await db.execute(
                "SELECT client_id_sealed, client_secret_sealed FROM google_apps WHERE user_id = ?",
                (user_id,))).fetchone()
        if row is None:
            return None
        dek = await self._dek(user_id)
        return GoogleApp(_open(row[0], dek, user_id, "google_apps", "client_id"),
                         _open(row[1], dek, user_id, "google_apps", "client_secret"))

    async def put_app(self, user_id: str, app: GoogleApp) -> None:
        dek = await self._dek(user_id)
        async with db_session(self._config) as db:
            await db.execute(
                "INSERT INTO google_apps (user_id, client_id_sealed, client_secret_sealed, updated_at) "
                "VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET client_id_sealed = excluded.client_id_sealed, "
                "client_secret_sealed = excluded.client_secret_sealed, updated_at = excluded.updated_at",
                (user_id, _seal(app.client_id, dek, user_id, "google_apps", "client_id"),
                 _seal(app.client_secret, dek, user_id, "google_apps", "client_secret"), _now()))
            await db.commit()

    async def upsert_account(self, user_id: str, *, email: str, name: str, refresh_token: str,
                             scopes: tuple[str, ...], main_bot_id: str) -> GoogleAccount:
        dek = await self._dek(user_id)
        key, now = email_key(dek, email), _now()
        sealed_token = _seal(refresh_token, dek, user_id, "google_accounts", "refresh_token")
        async with db_session(self._config) as db:
            row = await (await db.execute("SELECT id FROM google_accounts WHERE user_id = ? AND email_key = ?",
                                          (user_id, key))).fetchone()
            if row is not None:
                account_id = row[0]
                await db.execute(
                    "UPDATE google_accounts SET refresh_token_sealed = ?, scopes = ?, signed_in_at = ?, "
                    "state = 'ok', lasting = 0, expired_told_at = NULL WHERE id = ? AND user_id = ?",
                    (sealed_token, json.dumps(list(scopes)), now, account_id, user_id))
            else:
                count = (await (await db.execute("SELECT count(*) FROM google_accounts WHERE user_id = ?",
                                                 (user_id,))).fetchone())[0]
                if count >= GOOGLE_ACCOUNTS_PER_USER_MAX:
                    raise GoogleRefused(f"You can add up to {GOOGLE_ACCOUNTS_PER_USER_MAX} Google accounts.")
                account_id = str(uuid4())
                await db.execute(
                    "INSERT INTO google_accounts (id, user_id, name_sealed, email_sealed, email_key, "
                    "refresh_token_sealed, scopes, bot_ids, signed_in_at, lasting, state, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,0,'ok',?)",
                    (account_id, user_id, _seal(_clean_name(name), dek, user_id, "google_accounts", "name"),
                     _seal(email.strip(), dek, user_id, "google_accounts", "email"), key, sealed_token,
                     json.dumps(list(scopes)), json.dumps([main_bot_id]), now, now))
            await db.commit()
        made = await self.account(user_id, account_id)
        if made is None:
            raise RuntimeError("The Google account could not be read back.")
        return made

    async def accounts(self, user_id: str) -> tuple[GoogleAccount, ...]:
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                f"SELECT {_COLUMNS} FROM google_accounts WHERE user_id = ? ORDER BY created_at, id",
                (user_id,))).fetchall()
        if not rows:
            return ()
        dek = await self._dek(user_id)
        return tuple(_to_account(row, dek) for row in rows)

    async def account(self, user_id: str, account_id: str) -> GoogleAccount | None:
        return next((a for a in await self.accounts(user_id) if a.id == account_id), None)

    async def for_bot(self, user_id: str, bot_id: str) -> tuple[GoogleAccount, ...]:
        return tuple(a for a in await self.accounts(user_id) if bot_id in a.bot_ids)

    async def refresh_token_of(self, user_id: str, account_id: str) -> str | None:
        """The token, for the one request that sends it. Never stored on a ``GoogleAccount``."""
        async with db_session(self._config) as db:
            row = await (await db.execute(
                "SELECT refresh_token_sealed FROM google_accounts WHERE id = ? AND user_id = ?",
                (account_id, user_id))).fetchone()
        if row is None:
            return None
        return _open(row[0], await self._dek(user_id), user_id, "google_accounts", "refresh_token")

    async def _update(self, user_id: str, account_id: str, sets: str, params: tuple) -> GoogleAccount | None:
        async with db_session(self._config) as db:
            await db.execute(f"UPDATE google_accounts SET {sets} WHERE id = ? AND user_id = ?",
                             (*params, account_id, user_id))
            await db.commit()
        return await self.account(user_id, account_id)

    async def rename(self, user_id: str, account_id: str, name: str) -> GoogleAccount | None:
        sealed = _seal(_clean_name(name), await self._dek(user_id), user_id, "google_accounts", "name")
        return await self._update(user_id, account_id, "name_sealed = ?", (sealed,))

    async def set_bots(self, user_id: str, account_id: str, bot_ids: tuple[str, ...]) -> GoogleAccount | None:
        return await self._update(user_id, account_id, "bot_ids = ?", (json.dumps(list(dict.fromkeys(bot_ids))),))

    async def mark(self, user_id: str, account_id: str, *, state: str | None = None, lasting: bool | None = None,
                   expired_told_at: str | None | object = _UNSET) -> GoogleAccount | None:
        parts: list[tuple[str, object]] = []
        if state is not None:
            parts.append(("state = ?", state))
        if lasting is not None:
            parts.append(("lasting = ?", int(lasting)))
        if expired_told_at is not _UNSET:
            parts.append(("expired_told_at = ?", expired_told_at))
        if not parts:
            return await self.account(user_id, account_id)
        return await self._update(user_id, account_id, ", ".join(p[0] for p in parts), tuple(p[1] for p in parts))

    async def delete(self, user_id: str, account_id: str) -> bool:
        async with db_session(self._config) as db:
            cursor = await db.execute("DELETE FROM google_accounts WHERE id = ? AND user_id = ?",
                                      (account_id, user_id))
            await db.commit()
        return cursor.rowcount > 0
