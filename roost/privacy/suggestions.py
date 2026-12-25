"""``SuggestionStore``: names the local finder only *suggests* (docs/plans/2026-12-19-roost-names-you-choose). The user
picks Hide (it joins the private-names list) or Don't hide (dismissed, never suggested again). A name is sealed under
``name_suggestions:name``; ``name_key`` is the same keyed HMAC as a listed name's, so one row per folded name. Every
query names ``user_id``."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Iterable
from uuid import uuid4

from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.privacy.constants import NAME_MAX_CHARS, NAME_SUGGEST_MIN_CHARS, NAME_SUGGESTIONS_MAX
from roost.privacy.mask import Mask
from roost.privacy.names import ListedName
from roost.privacy.store import (
    NameExists,
    NameNotFound,
    PrivateNameStore,
    _check,
    _clean_note,
    _name_key,
    _now,
    _open,
    _seal,
)

logger = logging.getLogger(__name__)

SUGGESTED_KIND = "person"
SUGGESTION_GONE_TEXT = "That suggestion is gone."


@dataclass(frozen=True)
class Suggestion:
    id: str
    kind: str
    name: str
    seen: int
    created_at: str


class SuggestionStore:
    def __init__(self, names: PrivateNameStore) -> None:
        self._names = names
        self._config = names.config

    async def suggest(self, user_id: str, finds: Iterable[tuple[str, str]]) -> None:
        """Offer each (kind, value) find; only people are kept."""
        values = [v.strip() for kind, v in finds if kind == SUGGESTED_KIND]
        values = [v for v in values if NAME_SUGGEST_MIN_CHARS <= len(v) <= NAME_MAX_CHARS]
        if not values:
            return
        dek = await get_user_dek(self._config, user_id)
        listed = await self._listed_keys(dek, user_id)
        async with db_session(self._config) as db:
            for value in values:
                key = _name_key(dek, value)
                if key in listed:
                    continue
                row = await (await db.execute("SELECT id, state FROM name_suggestions WHERE user_id = ? AND name_key = ?",
                                              (user_id, key))).fetchone()
                if row is None:
                    await self._insert(db, dek, user_id, key, value)
                elif row["state"] == "open":
                    await db.execute("UPDATE name_suggestions SET seen = seen + 1, updated_at = ? "
                                     "WHERE id = ? AND user_id = ?", (_now(), row["id"], user_id))
            await db.commit()

    @staticmethod
    async def _insert(db, dek: bytes, user_id: str, key: str, value: str) -> None:
        now = _now()
        await db.execute(
            "INSERT INTO name_suggestions (id, user_id, kind, name, name_key, state, seen, created_at, updated_at)"
            " VALUES (?,?,?,?,?,'open',1,?,?)",
            (str(uuid4()), user_id, SUGGESTED_KIND, _seal(dek, user_id, "name_suggestions", "name", value), key, now, now))
        await db.execute(
            "DELETE FROM name_suggestions WHERE user_id = ? AND state = 'open' AND id IN ("
            "SELECT id FROM name_suggestions WHERE user_id = ? AND state = 'open' "
            "ORDER BY updated_at DESC, created_at DESC LIMIT -1 OFFSET ?)", (user_id, user_id, NAME_SUGGESTIONS_MAX))

    async def _listed_keys(self, dek: bytes, user_id: str) -> set[str]:
        """The keys of every listed name and its other spellings."""
        return {_name_key(dek, s) for entry in await self._names.list(user_id) for s in (entry.name, *entry.variants)}

    async def suggestions(self, user_id: str) -> tuple[Suggestion, ...]:
        """Open suggestions, newest first, minus any name listed since (any spelling)."""
        dek = await get_user_dek(self._config, user_id)
        listed = await self._listed_keys(dek, user_id)
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                "SELECT * FROM name_suggestions WHERE user_id = ? AND state = 'open' "
                "ORDER BY updated_at DESC, created_at DESC", (user_id,))).fetchall()
        return tuple(Suggestion(r["id"], r["kind"], _open(dek, user_id, "name_suggestions", "name", r["name"]),
                                int(r["seen"]), r["created_at"]) for r in rows if r["name_key"] not in listed)

    async def _open_row(self, user_id: str, suggestion_id: str) -> Suggestion:
        """The open suggestion, listed since or not; another user's id or a dismissed one is ``NameNotFound``."""
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            row = await (await db.execute(
                "SELECT * FROM name_suggestions WHERE id = ? AND user_id = ? AND state = 'open'",
                (suggestion_id, user_id))).fetchone()
        if row is None:
            raise NameNotFound(SUGGESTION_GONE_TEXT)
        return Suggestion(row["id"], row["kind"], _open(dek, user_id, "name_suggestions", "name", row["name"]),
                          int(row["seen"]), row["created_at"])

    async def _listed_as(self, dek: bytes, user_id: str, name: str) -> ListedName | None:
        key = _name_key(dek, name)
        return next((entry for entry in await self._names.list(user_id)
                     if key in {_name_key(dek, s) for s in (entry.name, *entry.variants)}), None)

    async def _list_in(self, db, dek: bytes, user_id: str, name: str, note: str) -> ListedName | None:
        """List ``name`` inside the caller's transaction; ``None`` when it was listed meanwhile."""
        new_id = str(uuid4())
        try:
            await self._names._insert(db, dek, user_id, new_id, SUGGESTED_KIND, name, (), note)
        except NameExists:
            return None
        return ListedName(new_id, SUGGESTED_KIND, name, (), note)

    async def hide_suggestion(self, user_id: str, suggestion_id: str, note: str = "") -> ListedName:
        """List the suggested name with its note and drop the suggestion, in one transaction. A name already listed
        (any spelling) is not listed twice: the suggestion goes and the listed name comes back."""
        item = await self._open_row(user_id, suggestion_id)
        clean, _ = _check(item.kind, item.name, ())
        kept_note = _clean_note(note)
        dek = await get_user_dek(self._config, user_id)
        made = await self._listed_as(dek, user_id, clean)
        async with db_session(self._config) as db:
            await db.execute("BEGIN IMMEDIATE")          # the insert and the delete are one step
            try:
                made = made or await self._list_in(db, dek, user_id, clean, kept_note)
                await db.execute("DELETE FROM name_suggestions WHERE id = ? AND user_id = ?", (suggestion_id, user_id))
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        made = made or await self._listed_as(dek, user_id, clean)
        if made is None:
            raise NameNotFound(SUGGESTION_GONE_TEXT)
        return made

    async def dismiss_suggestion(self, user_id: str, suggestion_id: str) -> None:
        await self._open_row(user_id, suggestion_id)
        async with db_session(self._config) as db:
            await db.execute("UPDATE name_suggestions SET state = 'dismissed', updated_at = ? "
                             "WHERE id = ? AND user_id = ?", (_now(), suggestion_id, user_id))
            await db.commit()

    async def seed_from_maps(self, user_id: str) -> int:
        """Once per user: suggest every person a chat's name finder found. Returns how many were offered."""
        async with db_session(self._config) as db:
            done = await (await db.execute("SELECT suggestions_seeded FROM privacy_settings WHERE user_id = ?",
                                           (user_id,))).fetchone()
            if done and done["suggestions_seeded"]:
                return 0
            rows = await (await db.execute("SELECT map FROM privacy_maps WHERE user_id = ?", (user_id,))).fetchall()
        dek = await get_user_dek(self._config, user_id)
        finds = [find for row in rows for find in _found_people(dek, user_id, row["map"])]
        await self.suggest(user_id, finds)
        async with db_session(self._config) as db:
            await db.execute(
                "INSERT INTO privacy_settings (user_id, suggestions_seeded, updated_at) VALUES (?,1,?)"
                " ON CONFLICT(user_id) DO UPDATE SET suggestions_seeded = 1", (user_id, _now()))
            await db.commit()
        return len(finds)


def _found_people(dek: bytes, user_id: str, sealed: str) -> tuple[tuple[str, str], ...]:
    """The people one stored chat map's old finder found; a map that does not open or parse gives none (logged by
    the error's type only: its message could quote a private value)."""
    try:
        data = json.loads(_open(dek, user_id, "privacy_maps", "map", sealed) or "{}")
        mask = Mask(tuple((str(k), str(v)) for k, v in data.get("keys", ())),
                    tuple((str(k), str(v)) for k, v in data.get("values", ())))
        keys = tuple(str(key) for key in data.get("found", ()))
    except Exception as error:
        logger.warning("Name suggestions: skipped a chat map that did not open (%s)", type(error).__name__)
        return ()
    values = ((key, mask.value_of(key)) for key in keys if key.startswith(f"{SUGGESTED_KIND}:"))
    return tuple((SUGGESTED_KIND, value) for _, value in values if value is not None)
