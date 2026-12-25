"""``chat_files`` (schema v57): files you send to a bot, the name and the bytes sealed under ``chat_files:name``
and ``chat_files:blob``. Every query names ``user_id``; a file of yours joins a message once (``attach``). A mail
attachment a bot kept is a ``mail`` row with no message: it never joins one and never counts as an upload."""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Literal
from uuid import uuid4

from roost.config import Config
from roost.crypto.encryption import decrypt, decrypt_field, encrypt, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.files.kinds import mime_for

logger = logging.getLogger(__name__)
FileSource = Literal["you", "mail", "drive", "bot"]
_NAME_AAD = "chat_files:name"
_BLOB_AAD = "chat_files:blob"


class FileDamaged(Exception):
    """A stored file that can't be opened (damaged or sealed under another key)."""


@dataclass(frozen=True)
class FileMeta:
    id: str
    name: str
    kind: str
    size: int
    source: str
    created_at: str
    origin: str = ""     # source ``bot``: where send_file took it from (roost/files/origin.py); "" when fetched

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind, "size": self.size, "source": self.source,
                "created_at": self.created_at}


@dataclass(frozen=True)
class StoredFile:
    meta: FileMeta
    mime: str
    data: bytes
    thread_id: str


def _marks(n: int) -> str:
    return ",".join("?" * n)


class ChatFileStore:
    def __init__(self, config: Config) -> None:
        self._config = config

    async def add(self, user_id: str, thread_id: str, name: str, kind: str, data: bytes, *,
                  source: FileSource = "you") -> StoredFile:
        """Seal and keep ``data``; loose (no message) until ``attach``."""
        return await self._insert(user_id, thread_id, None, name, kind, data, source)

    async def add_bot_file(self, user_id: str, thread_id: str, message_id: str, name: str, kind: str,
                           data: bytes, *, origin: str = "") -> StoredFile:
        """A file a bot fetched from a link, or sent with send_file (``origin``), kept on the bot's own message (source
        ``bot``), in one insert."""
        return await self._insert(user_id, thread_id, message_id, name, kind, data, "bot", origin=origin)

    async def _insert(self, user_id: str, thread_id: str, message_id: str | None, name: str, kind: str,
                      data: bytes, source: FileSource, *, origin: str = "") -> StoredFile:
        dek = await get_user_dek(self._config, user_id)
        sealed_name = encrypt(name, dek, user_aad(user_id, _NAME_AAD))
        blob = encrypt(base64.b64encode(data).decode("ascii"), dek, user_aad(user_id, _BLOB_AAD))
        file_id, now, mime = str(uuid4()), datetime.now(timezone.utc).isoformat(), mime_for(kind, data)
        async with db_session(self._config) as db:
            await db.execute(
                "INSERT INTO chat_files (id, user_id, thread_id, message_id, name_sealed, kind, mime, bytes, "
                "source, blob, created_at, origin) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (file_id, user_id, thread_id, message_id, sealed_name, kind, mime, len(data), source, blob, now,
                 origin))
            await db.commit()
        return StoredFile(FileMeta(file_id, name, kind, len(data), source, now, origin), mime, data, thread_id)

    async def get(self, user_id: str, file_id: str) -> StoredFile | None:
        """One file with its bytes; ``None`` for an unknown id or another user's."""
        async with db_session(self._config) as db:
            row = await (await db.execute(
                "SELECT id, thread_id, name_sealed, kind, mime, bytes, source, blob, created_at, origin FROM chat_files "
                "WHERE id = ? AND user_id = ?", (file_id, user_id))).fetchone()
        if row is None:
            return None
        dek = await get_user_dek(self._config, user_id)
        data = self._open_blob(row["blob"], dek, user_id)
        return StoredFile(self._meta(row, dek, user_id), row["mime"], data, row["thread_id"])

    async def loose_since(self, user_id: str, thread_id: str, seconds: int) -> int:
        """How many files were uploaded to this thread in the last ``seconds`` and not yet sent."""
        since = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
        async with db_session(self._config) as db:
            row = await (await db.execute(
                "SELECT COUNT(*) FROM chat_files WHERE user_id = ? AND thread_id = ? AND message_id IS NULL "
                "AND source = 'you' AND created_at > ?", (user_id, thread_id, since))).fetchone()
        return int(row[0])

    async def usable(self, user_id: str, thread_id: str, ids: Iterable[str]) -> bool:
        """Whether every id is a loose file of yours in this thread (checked before the message is stored)."""
        wanted = tuple(dict.fromkeys(ids))
        if not wanted:
            return True
        async with db_session(self._config) as db:
            row = await (await db.execute(
                f"SELECT COUNT(*) FROM chat_files WHERE user_id = ? AND thread_id = ? AND message_id IS NULL "
                f"AND source = 'you' AND id IN ({_marks(len(wanted))})", (user_id, thread_id, *wanted))).fetchone()
        return int(row[0]) == len(wanted)

    async def attach(self, user_id: str, thread_id: str, message_id: str, ids: Iterable[str]) -> bool:
        """Join every loose file in ``ids`` (yours, this thread's) to ``message_id``; all or none."""
        wanted = tuple(dict.fromkeys(ids))
        if not wanted:
            return True
        async with db_session(self._config) as db:
            cursor = await db.execute(
                f"UPDATE chat_files SET message_id = ? WHERE user_id = ? AND thread_id = ? AND message_id IS NULL "
                f"AND source = 'you' AND id IN ({_marks(len(wanted))})", (message_id, user_id, thread_id, *wanted))
            if cursor.rowcount != len(wanted):
                await db.rollback()
                return False
            await db.commit()
        return True

    async def for_messages(self, user_id: str, message_ids: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
        """Each message's files in the wire shape, in the order they were added."""
        ids = tuple(dict.fromkeys(message_ids))
        if not ids:
            return {}
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                f"SELECT id, message_id, name_sealed, kind, bytes, source, created_at, origin FROM chat_files "
                f"WHERE user_id = ? AND message_id IN ({_marks(len(ids))}) ORDER BY created_at, rowid",
                (user_id, *ids))).fetchall()
        dek = await get_user_dek(self._config, user_id) if rows else b""
        found: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            found.setdefault(row["message_id"], []).append(self._meta(row, dek, user_id).to_json())
        return found

    async def files_in(self, user_id: str, thread_id: str, limit: int,
                       source: str | None = None) -> tuple[FileMeta, ...]:
        """The newest ``limit`` files sent in this thread (on a message), oldest first; ``source`` keeps one kind.
        A picture row (from before pictures were refused as files) is never listed: pictures go the picture way."""
        only, extra = ("AND source = ? ", (source,)) if source else ("", ())
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                "SELECT id, name_sealed, kind, bytes, source, created_at, origin FROM chat_files WHERE user_id = ? "
                f"AND thread_id = ? AND message_id IS NOT NULL AND kind != 'image' {only}ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (user_id, thread_id, *extra, limit))).fetchall()
        dek = await get_user_dek(self._config, user_id) if rows else b""
        return tuple(self._meta(row, dek, user_id) for row in reversed(rows))

    async def mail_files(self, user_id: str, thread_id: str, limit: int) -> tuple[FileMeta, ...]:
        """The newest ``limit`` mail attachments a bot kept in this thread (source ``mail``, never on a message),
        oldest first. A picture is never listed."""
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                "SELECT id, name_sealed, kind, bytes, source, created_at, origin FROM chat_files WHERE user_id = ? "
                "AND thread_id = ? AND message_id IS NULL AND source = 'mail' AND kind != 'image' "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?", (user_id, thread_id, limit))).fetchall()
        dek = await get_user_dek(self._config, user_id) if rows else b""
        return tuple(self._meta(row, dek, user_id) for row in reversed(rows))

    async def bot_files(self, user_id: str, thread_id: str, limit: int) -> tuple[FileMeta, ...]:
        """The newest ``limit`` files bots fetched in this thread (source ``bot``, on a message, any kind, a picture
        too), oldest first."""
        async with db_session(self._config) as db:
            rows = await (await db.execute(
                "SELECT id, name_sealed, kind, bytes, source, created_at, origin FROM chat_files WHERE user_id = ? "
                "AND thread_id = ? AND message_id IS NOT NULL AND source = 'bot' "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?", (user_id, thread_id, limit))).fetchall()
        dek = await get_user_dek(self._config, user_id) if rows else b""
        return tuple(self._meta(row, dek, user_id) for row in reversed(rows))

    @staticmethod
    def _open_blob(sealed: str, dek: bytes, user_id: str) -> bytes:
        """The file's bytes; a blob that won't open raises ``FileDamaged``, never empty bytes."""
        try:
            return base64.b64decode(decrypt(sealed, dek, user_aad(user_id, _BLOB_AAD)))
        except Exception as exc:
            logger.error("A stored file could not be opened for user %s", user_id, exc_info=True)
            raise FileDamaged("This file can't be opened.") from exc

    @staticmethod
    def _meta(row: Any, dek: bytes, user_id: str) -> FileMeta:
        name = decrypt_field(row["name_sealed"], dek, user_aad(user_id, _NAME_AAD), fallback="") or ""
        return FileMeta(row["id"], name, row["kind"], row["bytes"], row["source"], row["created_at"],
                        row["origin"])
