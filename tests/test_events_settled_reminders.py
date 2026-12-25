"""A resumed phone must not ring for a reminder whose task you already finished (owner, 2026-12-04): a replayed
reminder Report whose task is no longer open carries ``task_settled``; every other frame passes as it was."""

from __future__ import annotations

import json
from dataclasses import dataclass

from roost.events.settled_reminders import mark_settled_reminders


@dataclass(frozen=True)
class _Task:
    status: str


class _Tasks:
    def __init__(self, tasks: dict[str, _Task]) -> None:
        self._tasks = tasks
        self.asked: list[tuple[str, str]] = []

    async def get(self, user_id: str, task_id: str) -> _Task | None:
        self.asked.append((user_id, task_id))
        return self._tasks.get(task_id)


def _reminder(seq: int, task_id: str | None, source: str = "reminder") -> dict:
    body = json.dumps({"source": source, "headline": "Call Francis", "text": "", "task_id": task_id})
    return {"type": "message", "seq": seq, "message": {"id": f"m{seq}", "kind": "report", "role": "bot",
                                                       "body": body}}


async def test_a_reminder_for_a_done_failed_or_deleted_task_is_marked_settled():
    tasks = _Tasks({"done": _Task("done"), "failed": _Task("failed")})
    frames = [_reminder(1, "done"), _reminder(2, "failed"), _reminder(3, "gone")]
    out = await mark_settled_reminders(frames, "u1", tasks)
    assert [f.get("task_settled") for f in out] == [True, True, True]
    assert frames[0].get("task_settled") is None          # the input frames are never changed
    assert tasks.asked == [("u1", "done"), ("u1", "failed"), ("u1", "gone")]


async def test_an_open_task_a_routine_report_and_other_frames_pass_as_they_were():
    tasks = _Tasks({"open": _Task("todo"), "busy": _Task("in_progress")})
    frames = [
        _reminder(1, "open"), _reminder(2, "busy"), _reminder(3, None), _reminder(4, "open", source="routine"),
        {"type": "bot_status", "seq": 5, "bot_id": "b"},
        {"type": "message", "seq": 6, "message": {"kind": "report", "body": "not json"}},
        {"type": "message", "seq": 7, "message": {"kind": "text", "body": "hi"}},
    ]
    out = await mark_settled_reminders(frames, "u1", tasks)
    assert out == frames
    assert tasks.asked == [("u1", "open"), ("u1", "busy")]


async def test_without_a_task_reader_nothing_changes():
    frames = [_reminder(1, "done")]
    assert await mark_settled_reminders(frames, "u1", None) == frames
