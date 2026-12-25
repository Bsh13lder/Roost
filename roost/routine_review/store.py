"""``RoutineReviewStore``: skipped calls (``review_skips``, schema v52: routine, handoff and room skips) and
allowances per tool, or per act and host (``routine_allowances``).

A skip's one ``PendingCall`` is ``enc:v2`` under ``review_skips:steps``; a row copied from v51 (``migrated = 1``)
keeps its ``routine_skips:steps`` seal, which ``_skip`` falls back to. An allowance's words are ``enc:v2`` under
``routine_allowances:words``. Every query names ``user_id``, so another user's id reads as none and changes nothing.
``close_skip`` is a guarded UPDATE that only an open skip can win."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import aiosqlite

from roost.approvals.models import PendingCall, steps_from_json, steps_json
from roost.computer_use.fence import site_of
from roost.computer_use.models import resolution_from_json
from roost.config import Config
from roost.crypto.encryption import decrypt_field, encrypt, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.routine_review.constants import ROUTINE_ALLOWANCES_PER_ROUTINE_MAX, ROUTINE_SKIPS_LIST_MAX
from roost.routine_review.models import ROUTINE_SOURCE, Allowance, RoutineSkip, SkipSource, SkipState
from roost.routine_review.words import words_for

_SKIP_COLUMNS = ("id, user_id, bot_id, routine_id, source, run_id, thread_id, chat_thread_id, tool, act_host, state, "
                 "steps, migrated, created_at, closed_at")
_ALLOW_COLUMNS = "id, user_id, bot_id, routine_id, tool, host, words, created_at, revoked_at"
_STEPS_AAD = "review_skips:steps"
_V51_STEPS_AAD = "routine_skips:steps"   # rows v52 copied from routine_skips
_WORDS_AAD = "routine_allowances:words"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _act_host(step: PendingCall) -> str | None:
    """An act step's site from its frozen resolution (``www.`` dropped, as the fence and an allowance read it); None
    for a record step or a resolution that can't be read."""
    if step.act is None:
        return None
    try:
        return site_of(resolution_from_json(step.act).host) or None
    except (ValueError, TypeError):
        return None


def _steps_text(row: aiosqlite.Row, dek: bytes) -> str:
    """A row v52 copied from v51 keeps its ``routine_skips:steps`` seal; every other row is ``review_skips:steps``."""
    aad = _V51_STEPS_AAD if row["migrated"] else _STEPS_AAD
    return decrypt_field(row["steps"], dek, user_aad(row["user_id"], aad), fallback="") or ""


def _skip(row: aiosqlite.Row, dek: bytes) -> RoutineSkip:
    text = _steps_text(row, dek)
    steps = steps_from_json(text) if text else ()
    step = steps[0] if steps else PendingCall(tool=row["tool"], arguments={}, topic=None, title="")
    return RoutineSkip(
        id=row["id"], user_id=row["user_id"], bot_id=row["bot_id"], routine_id=row["routine_id"],
        run_id=row["run_id"], thread_id=row["thread_id"], tool=row["tool"], state=row["state"], step=step,
        created_at=row["created_at"], closed_at=row["closed_at"], source=row["source"],
        chat_thread_id=row["chat_thread_id"], act_host=row["act_host"])


def _allowance(row: aiosqlite.Row, dek: bytes) -> Allowance:
    user_id = row["user_id"]
    return Allowance(
        id=row["id"], user_id=user_id, bot_id=row["bot_id"], routine_id=row["routine_id"], tool=row["tool"],
        words=decrypt_field(row["words"], dek, user_aad(user_id, _WORDS_AAD), fallback="") or "",
        created_at=row["created_at"], revoked_at=row["revoked_at"], host=row["host"])


class RoutineReviewStore:
    def __init__(self, config: Config) -> None:
        self._config = config

    async def add_skip(self, user_id: str, *, bot_id: str, routine_id: str | None, run_id: str, thread_id: str,
                       step: PendingCall, source: SkipSource = ROUTINE_SOURCE,
                       chat_thread_id: str | None = None) -> RoutineSkip:
        """Keep a call the reviewer did not run. ``routine_id`` is None for a chain rooted in your own words."""
        dek = await get_user_dek(self._config, user_id)
        skip_id = str(uuid4())
        sealed = encrypt(steps_json((step,)), dek, user_aad(user_id, _STEPS_AAD))
        async with db_session(self._config) as db:
            await db.execute(
                f"INSERT INTO review_skips ({_SKIP_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,'open',?,0,?,NULL)",
                (skip_id, user_id, bot_id, routine_id, source, run_id, thread_id, chat_thread_id, step.tool,
                 _act_host(step), sealed, _now()))
            await db.commit()
        found = await self.get_skip(user_id, skip_id)
        assert found is not None
        return found

    async def get_skip(self, user_id: str, skip_id: str) -> RoutineSkip | None:
        found = await self._skips("AND id = ?", (skip_id,), 1, user_id)
        return found[0] if found else None

    async def get_skips(self, user_id: str, ids: tuple[str, ...]) -> tuple[RoutineSkip, ...]:
        """This user's skips among ``ids`` (at most ``ROUTINE_SKIPS_LIST_MAX``), in the order of ``ids``."""
        ids = ids[:ROUTINE_SKIPS_LIST_MAX]
        if not ids:
            return ()
        marks = ",".join("?" * len(ids))
        found = {skip.id: skip for skip in await self._skips(f"AND id IN ({marks})", ids, len(ids), user_id)}
        return tuple(found[skip_id] for skip_id in ids if skip_id in found)

    async def open_skips(self, user_id: str, *, routine_id: str | None = None,
                         limit: int = ROUTINE_SKIPS_LIST_MAX,
                         bot_ids: tuple[str, ...] | None = None) -> tuple[RoutineSkip, ...]:
        """Open skips newest first. ``bot_ids`` limits the read to those bots, before the cap."""
        extra, params = "AND state = 'open'", ()
        if routine_id is not None:
            extra, params = f"{extra} AND routine_id = ?", (routine_id,)
        if bot_ids is not None:
            if not bot_ids:
                return ()
            extra, params = f"{extra} AND bot_id IN ({','.join('?' * len(bot_ids))})", (*params, *bot_ids)
        return await self._skips(extra, params, min(limit, ROUTINE_SKIPS_LIST_MAX), user_id,
                                 order="created_at DESC, id")   # newest first (R6.1)

    async def skips_for_run(self, user_id: str, run_id: str) -> tuple[RoutineSkip, ...]:
        return await self._skips("AND run_id = ?", (run_id,), ROUTINE_SKIPS_LIST_MAX, user_id)

    async def skips_since(self, user_id: str, routine_id: str, since: str) -> tuple[RoutineSkip, ...]:
        """The routine's skips kept at or after ``since`` (a UTC ISO time): one routine run's, for its Report."""
        return await self._skips("AND routine_id = ? AND created_at >= ?", (routine_id, since),
                                 ROUTINE_SKIPS_LIST_MAX, user_id)

    async def count_for_run(self, user_id: str, run_id: str) -> int:
        return await self._count("run_id = ?", (run_id,), user_id)

    async def count_today(self, user_id: str, routine_id: str, *, since_utc: str) -> int:
        """The routine's skips (any source) kept at or after ``since_utc``: the caller's local midnight (A7)."""
        return await self._count("routine_id = ? AND created_at >= ?", (routine_id, since_utc), user_id)

    async def _count(self, where: str, params: tuple, user_id: str) -> int:
        async with db_session(self._config) as db:
            row = await (await db.execute(
                f"SELECT COUNT(*) FROM review_skips WHERE user_id = ? AND {where}", (user_id, *params))).fetchone()
        return int(row[0])

    async def close_skip(self, user_id: str, skip_id: str, state: SkipState) -> RoutineSkip | None:
        """Close an open skip; None when it is not this user's or was closed already (the first close wins)."""
        async with db_session(self._config) as db:
            cursor = await db.execute(
                "UPDATE review_skips SET state = ?, closed_at = ? WHERE id = ? AND user_id = ? AND state = 'open'",
                (state, _now(), skip_id, user_id))
            await db.commit()
        return await self.get_skip(user_id, skip_id) if cursor.rowcount == 1 else None

    async def mark_failed(self, user_id: str, skip_id: str) -> RoutineSkip | None:
        """A skip claimed as ``done`` whose call then did not run: ``failed``. None when it was not ``done``."""
        async with db_session(self._config) as db:
            cursor = await db.execute(
                "UPDATE review_skips SET state = 'failed' WHERE id = ? AND user_id = ? AND state = 'done'",
                (skip_id, user_id))
            await db.commit()
        return await self.get_skip(user_id, skip_id) if cursor.rowcount == 1 else None

    async def add_allowance(self, user_id: str, routine_id: str, tool: str, *, host: str | None = None) -> Allowance:
        """Allow ``tool`` (or an act, "act:send" on ``host``) in this routine; a live allowance with the same tool and
        host is revoked in the same transaction. ``LookupError`` when the routine is not the user's, ``ValueError``
        for an act with no host or an action Roost has no words for."""
        site = None if host is None else (site_of(host) or None)   # the key matches the skip's act_host
        words = words_for(tool, site)
        dek = await get_user_dek(self._config, user_id)
        new_id, now = str(uuid4()), _now()
        sealed = encrypt(words, dek, user_aad(user_id, _WORDS_AAD))
        async with db_session(self._config) as db:
            owner = await (await db.execute("SELECT bot_id FROM routines WHERE id = ? AND user_id = ?",
                                            (routine_id, user_id))).fetchone()
            if owner is None:
                raise LookupError(routine_id)
            await db.execute(
                "UPDATE routine_allowances SET revoked_at = ? WHERE user_id = ? AND routine_id = ? AND tool = ? "
                "AND host IS ? AND revoked_at IS NULL", (now, user_id, routine_id, tool, site))
            await db.execute(
                f"INSERT INTO routine_allowances ({_ALLOW_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,NULL)",
                (new_id, user_id, owner["bot_id"], routine_id, tool, site, sealed, now))
            await db.commit()
            row = await (await db.execute(f"SELECT {_ALLOW_COLUMNS} FROM routine_allowances WHERE id = ? AND user_id = ?",
                                          (new_id, user_id))).fetchone()
        return _allowance(row, dek)

    async def live_allowances(self, user_id: str, routine_id: str) -> tuple[Allowance, ...]:
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                f"SELECT {_ALLOW_COLUMNS} FROM routine_allowances WHERE user_id = ? AND routine_id = ? "
                "AND revoked_at IS NULL ORDER BY created_at, id LIMIT ?",
                (user_id, routine_id, ROUTINE_ALLOWANCES_PER_ROUTINE_MAX))).fetchall()
        return tuple(_allowance(row, dek) for row in rows)

    async def revoke_allowance(self, user_id: str, routine_id: str, allowance_id: str) -> bool:
        async with db_session(self._config) as db:
            cursor = await db.execute(
                "UPDATE routine_allowances SET revoked_at = ? WHERE id = ? AND user_id = ? AND routine_id = ? "
                "AND revoked_at IS NULL", (_now(), allowance_id, user_id, routine_id))
            await db.commit()
        return cursor.rowcount == 1

    async def _skips(self, extra: str, params: tuple, limit: int, user_id: str,
                     order: str = "created_at, id") -> tuple[RoutineSkip, ...]:
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                f"SELECT {_SKIP_COLUMNS} FROM review_skips WHERE user_id = ? {extra} "
                f"ORDER BY {order} LIMIT ?", (user_id, *params, limit))).fetchall()
        return tuple(_skip(row, dek) for row in rows)
