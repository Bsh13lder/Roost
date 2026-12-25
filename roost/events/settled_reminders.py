"""Reminders a resumed client must not ring for (owner, 2026-12-04: "I mark a task done and it still reminds me").

A phone that was away when a reminder fired gets that reminder's Report when it resumes (``WS /api/events``
replays every stored event after its cursor), even if you finished the task in the meantime. The replay keeps the
frame, so every chat still has the message, and marks it ``task_settled`` when its task is no longer open (done,
failed or deleted); the phone's notifications skip a marked reminder."""

from __future__ import annotations

import json
from typing import Any, Protocol

_OPEN = frozenset({"todo", "in_progress"})
SETTLED_KEY = "task_settled"


class TaskReader(Protocol):
    async def get(self, user_id: str, task_id: str) -> Any: ...


def reminder_task_id(frame: dict[str, Any]) -> str | None:
    """The task of a reminder Report frame, else None."""
    message = frame.get("message")
    if frame.get("type") != "message" or not isinstance(message, dict) or message.get("kind") != "report":
        return None
    try:
        body = json.loads(str(message.get("body") or ""))
    except ValueError:
        return None
    if not isinstance(body, dict) or body.get("source") != "reminder":
        return None
    task_id = body.get("task_id")
    return task_id if isinstance(task_id, str) and task_id else None


async def mark_settled_reminders(frames: list[dict[str, Any]], user_id: str,
                                 tasks: TaskReader | None) -> list[dict[str, Any]]:
    """The frames in order; a reminder whose task is no longer open comes back as a copy with ``task_settled``."""
    if tasks is None:
        return frames
    out: list[dict[str, Any]] = []
    for frame in frames:
        task_id = reminder_task_id(frame)
        if task_id is not None and await _settled(tasks, user_id, task_id):
            frame = {**frame, SETTLED_KEY: True}
        out.append(frame)
    return out


async def _settled(tasks: TaskReader, user_id: str, task_id: str) -> bool:
    task = await tasks.get(user_id, task_id)
    return task is None or getattr(task, "status", None) not in _OPEN
