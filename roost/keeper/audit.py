"""Keeper audit log — JSON lines at ``<database_dir>/keeper-audit.log``.

One line per decision: ``action``, ``bot_id``, ``result`` and a UTC
timestamp, plus (Mac file API only) a ``grant_id`` and a ``size``, or (computer
input only) the ``verb`` (click, move, key, type, scroll, open; never the text) and, for ``open``,
the app id. Deliberately
narrow — callers pass only those fields, so a ``cdp_token``, the ``keeper_secret``,
a file name or a path can never end up in this file by accident (there's no
parameter to put one in). It rotates by size like the other logs (``roost/log_rotation.py``).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from roost.log_rotation import LOG_BACKUP_COUNT, LOG_MAX_BYTES


class AuditLog:
    def __init__(self, path: Path, *, max_bytes: int = LOG_MAX_BYTES) -> None:
        self._path = path
        self._max_bytes = max_bytes
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self, action: str, bot_id: str, result: str, *, grant_id: str | None = None, size: int | None = None,
        verb: str | None = None, app: str | None = None,
    ) -> None:
        entry: dict[str, object] = {
            "action": action,
            "bot_id": bot_id,
            "result": result,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        if grant_id is not None:
            entry["grant_id"] = grant_id
        if size is not None:
            entry["size"] = size
        if verb is not None:
            entry["verb"] = verb
        if app is not None:
            entry["app"] = app
        line = json.dumps(entry) + "\n"
        self._rotate_for(len(line.encode("utf-8")))
        with self._path.open("a", encoding="utf-8") as f:
            f.write(line)

    def _rotate_for(self, incoming: int) -> None:
        """``keeper-audit.log`` → ``.1`` → … → ``.LOG_BACKUP_COUNT`` (the oldest dropped) when the next line
        would pass the limit."""
        try:
            size = self._path.stat().st_size
        except FileNotFoundError:
            return
        if size + incoming <= self._max_bytes:
            return
        for n in range(LOG_BACKUP_COUNT - 1, 0, -1):
            older = self._path.with_name(f"{self._path.name}.{n}")
            if older.exists():
                older.replace(self._path.with_name(f"{self._path.name}.{n + 1}"))
        self._path.replace(self._path.with_name(f"{self._path.name}.1"))
