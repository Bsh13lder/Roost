"""``PrivateNameStore``: the names the user lists for the privacy pass, each chat's placeholder map and the
find-names switch (docs/plans/2026-12-04-roost-private-names-design.md). A name and its variants are ``enc:v2`` under
``private_names:<column>``, a map under ``privacy_maps:map``; ``name_key`` is a keyed HMAC of the folded name, so one
row per name whatever its case or accents and nothing sits in plaintext. Every query names ``user_id``."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import cast
from uuid import uuid4

import aiosqlite

from roost.config import Config
from roost.crypto.encryption import decrypt_field, encrypt_field, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.privacy.constants import (
    LISTED_KINDS, NAME_KINDS, NAME_MAX_CHARS, NAME_NOTE_MAX_CHARS, NAME_VARIANTS_MAX, PLACEHOLDER_CLOSE, PLACEHOLDER_OPEN, PRIVATE_NAMES_MAX,
)
from roost.privacy.addresses import is_web_address
from roost.privacy.mask import Mask
from roost.privacy.names import ListedName, NameKind, fold

_KEY_LABEL = b"roost:private-name-key:v1"


class NameNotFound(LookupError):
    """No such listed name for this user."""


class NameExists(ValueError):
    """The user already lists this name (whatever its case or accents)."""


class NamesFull(RuntimeError):
    """The user already lists ``PRIVATE_NAMES_MAX`` names."""


class NameInvalid(ValueError):
    """A kind, name or variant the list cannot hold."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _name_key(dek: bytes, name: str) -> str:
    sub = hmac.new(dek, _KEY_LABEL, hashlib.sha256).digest()
    return hmac.new(sub, " ".join(fold(name).split()).encode("utf-8"), hashlib.sha256).hexdigest()


def _seal(dek: bytes, user_id: str, table: str, column: str, value: str) -> str:
    sealed = encrypt_field(value, dek, user_aad(user_id, f"{table}:{column}"))
    if sealed is None:
        raise ValueError("a private-names value did not seal")
    return sealed


def _open(dek: bytes, user_id: str, table: str, column: str, value: str) -> str:
    return decrypt_field(value, dek, user_aad(user_id, f"{table}:{column}")) or ""


def _check(kind: str, name: str, variants: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    """The trimmed name and variants, or ``NameInvalid`` with words the user can read."""
    if kind not in LISTED_KINDS:
        raise NameInvalid("Choose Person or Business.")
    clean = name.strip()
    if not clean or len(clean) > NAME_MAX_CHARS:
        raise NameInvalid(f"A name takes 1 to {NAME_MAX_CHARS} characters.")
    kept = tuple(v.strip() for v in variants)
    if len(kept) > NAME_VARIANTS_MAX:
        raise NameInvalid(f"A name takes at most {NAME_VARIANTS_MAX} other spellings.")
    if any(not v or len(v) > NAME_MAX_CHARS for v in kept):
        raise NameInvalid(f"Each other spelling takes 1 to {NAME_MAX_CHARS} characters.")
    return clean, kept


def _clean_note(note: str) -> str:
    """The one-line, trimmed note, or ``NameInvalid``."""
    clean = " ".join(note.split())
    if len(clean) > NAME_NOTE_MAX_CHARS:
        raise NameInvalid(f"A note takes at most {NAME_NOTE_MAX_CHARS} characters.")
    return clean


def _seal_note(dek: bytes, user_id: str, note: str) -> str | None:
    return _seal(dek, user_id, "private_names", "note", note) if note else None


def _listed(dek: bytes, row: aiosqlite.Row) -> ListedName:
    uid = row["user_id"]
    variants = json.loads(_open(dek, uid, "private_names", "variants", row["variants"]) or "[]")
    return ListedName(id=row["id"], kind=row["kind"], name=_open(dek, uid, "private_names", "name", row["name"]),
                      variants=tuple(str(v) for v in variants),
                      note=_open(dek, uid, "private_names", "note", row["note"]) if row["note"] else "")


def _without_web_addresses(mask: Mask) -> Mask:
    """``mask`` minus any web address a map saved before the model's web-address rule may hold (Gela's watcher,
    2026-12-09: ``⟦address 2⟧`` was https://web.whatsapp.com). Messages keep real values, so its number may be reused."""
    dropped = frozenset(placeholder for placeholder, value in mask.by_placeholder if is_web_address(value))
    if not dropped:
        return mask
    keys = frozenset(key for key, placeholder in mask.by_key if placeholder in dropped)
    return Mask(tuple(item for item in mask.by_key if item[0] not in keys),
                tuple(item for item in mask.by_placeholder if item[0] not in dropped),
                tuple(key for key in mask.found if key not in keys),
                tuple(key for key in mask.own if key not in keys))


class PrivateNameStore:
    def __init__(self, config: Config) -> None:
        self._config = config

    @property
    def config(self) -> Config:
        return self._config

    async def list(self, user_id: str) -> tuple[ListedName, ...]:
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                "SELECT * FROM private_names WHERE user_id = ? ORDER BY created_at, id", (user_id,))).fetchall()
        return tuple(_listed(dek, row) for row in rows)

    async def add(self, user_id: str, kind: str, name: str, variants: tuple[str, ...] = (),
                  note: str = "") -> ListedName:
        clean, kept = _check(kind, name, variants)
        kept_note = _clean_note(note)
        dek = await get_user_dek(self._config, user_id)
        new_id = str(uuid4())
        async with db_session(self._config) as db:
            await db.execute("BEGIN IMMEDIATE")          # the room check and the insert are one step
            try:
                await self._insert(db, dek, user_id, new_id, kind, clean, kept, kept_note)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return ListedName(new_id, cast(NameKind, kind), clean, kept, kept_note)

    async def _insert(self, db: aiosqlite.Connection, dek: bytes, user_id: str, new_id: str, kind: str, name: str,
                      variants: tuple[str, ...], note: str = "") -> None:
        count = (await (await db.execute("SELECT COUNT(*) FROM private_names WHERE user_id = ?",
                                         (user_id,))).fetchone())[0]
        if count >= PRIVATE_NAMES_MAX:
            raise NamesFull(f"You can list up to {PRIVATE_NAMES_MAX} names.")
        key = _name_key(dek, name)
        if await self._key_taken(db, user_id, key, None):
            raise NameExists("That name is already on your list.")
        await db.execute(
            "INSERT INTO private_names (id, user_id, kind, name, variants, name_key, created_at, note)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (new_id, user_id, kind, _seal(dek, user_id, "private_names", "name", name),
             _seal(dek, user_id, "private_names", "variants", json.dumps(list(variants))), key, _now(), _seal_note(dek, user_id, note)))

    @staticmethod
    async def _key_taken(db: aiosqlite.Connection, user_id: str, key: str, own_id: str | None) -> bool:
        row = await (await db.execute("SELECT id FROM private_names WHERE user_id = ? AND name_key = ?",
                                      (user_id, key))).fetchone()
        return row is not None and row["id"] != own_id

    async def update(self, user_id: str, name_id: str, *, name: str | None = None,
                     variants: tuple[str, ...] | None = None, kind: str | None = None,
                     note: str | None = None) -> ListedName:
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            row = await (await db.execute("SELECT * FROM private_names WHERE id = ? AND user_id = ?",
                                          (name_id, user_id))).fetchone()
            if row is None:
                raise NameNotFound("That name is not on your list.")
            current = _listed(dek, row)
            clean, kept = _check(kind or current.kind, current.name if name is None else name,
                                 current.variants if variants is None else variants)
            kept_note = current.note if note is None else _clean_note(note)
            key = _name_key(dek, clean)
            if await self._key_taken(db, user_id, key, name_id):
                raise NameExists("That name is already on your list.")
            await db.execute(
                "UPDATE private_names SET kind = ?, name = ?, variants = ?, name_key = ?, note = ? WHERE id = ? AND user_id = ?",
                (kind or current.kind, _seal(dek, user_id, "private_names", "name", clean),
                 _seal(dek, user_id, "private_names", "variants", json.dumps(list(kept))), key, _seal_note(dek, user_id, kept_note), name_id, user_id))
            await db.commit()
        return ListedName(name_id, cast(NameKind, kind or current.kind), clean, kept, kept_note)

    async def delete(self, user_id: str, name_id: str) -> None:
        async with db_session(self._config) as db:
            cursor = await db.execute("DELETE FROM private_names WHERE id = ? AND user_id = ?", (name_id, user_id))
            await db.commit()
        if cursor.rowcount == 0:
            raise NameNotFound("That name is not on your list.")

    async def thread_map(self, user_id: str, thread_id: str) -> Mask:
        """The name placeholders this chat has already handed out (an empty mask when there are none)."""
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            row = await (await db.execute("SELECT map FROM privacy_maps WHERE user_id = ? AND thread_id = ?",
                                          (user_id, thread_id))).fetchone()
        if row is None:
            return Mask()
        data = json.loads(_open(dek, user_id, "privacy_maps", "map", row["map"]) or "{}")
        return _without_web_addresses(Mask(tuple((str(k), str(v)) for k, v in data.get("keys", ())),
                                           tuple((str(k), str(v)) for k, v in data.get("values", ())),
                                           tuple(str(k) for k in data.get("found", ())),
                                           tuple(str(k) for k in data.get("own", ()))))   # older maps: no "own"

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None:
        """Keep the name and address entries of ``mask`` for this chat; contact details and numbers are never stored."""
        kinds = tuple(NAME_KINDS)
        payload = {
            "keys": [[k, v] for k, v in mask.by_key if k.split(":", 1)[0] in kinds],
            "values": [[k, v] for k, v in mask.by_placeholder
                       if k[len(PLACEHOLDER_OPEN):-len(PLACEHOLDER_CLOSE)].rsplit(" ", 1)[0] in kinds],
            "found": [k for k in mask.found if k.split(":", 1)[0] in kinds],
            "own": [k for k in mask.own if k.split(":", 1)[0] in kinds],
        }
        dek = await get_user_dek(self._config, user_id)
        sealed = _seal(dek, user_id, "privacy_maps", "map", json.dumps(payload))
        async with db_session(self._config) as db:
            owned = await (await db.execute("SELECT 1 FROM threads WHERE id = ? AND user_id = ?",
                                            (thread_id, user_id))).fetchone()
            if owned is None:
                raise NameNotFound("That chat was not found.")
            await db.execute(
                "INSERT INTO privacy_maps (user_id, thread_id, map, updated_at) VALUES (?,?,?,?)"
                " ON CONFLICT(user_id, thread_id) DO UPDATE SET map = excluded.map, updated_at = excluded.updated_at",
                (user_id, thread_id, sealed, _now()))
            await db.commit()

    async def find_names(self, user_id: str) -> bool:
        async with db_session(self._config) as db:
            row = await (await db.execute("SELECT find_names FROM privacy_settings WHERE user_id = ?",
                                          (user_id,))).fetchone()
        return bool(row["find_names"]) if row else False

    async def set_find_names(self, user_id: str, on: bool) -> None:
        async with db_session(self._config) as db:
            await db.execute(
                "INSERT INTO privacy_settings (user_id, find_names, updated_at) VALUES (?,?,?)"
                " ON CONFLICT(user_id) DO UPDATE SET find_names = excluded.find_names, updated_at = excluded.updated_at",
                (user_id, 1 if on else 0, _now()))
            await db.commit()
