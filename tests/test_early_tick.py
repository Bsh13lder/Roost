"""Owner, 2026-12-24: "I can't mark done these tasks". A repeating task ticked before its time (a 21:00 task at 00:25)
came straight back for the same day, because the next occurrence was only looked for after now."""

from __future__ import annotations

from datetime import datetime

import pytest

from roost.config import load_config
from roost.db.connection import init_db
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.tasks.models import TaskDraft
from roost.tasks.recurrence import next_occurrence_fields
from roost.tasks.service import TaskService
from roost.tasks.store import TaskStore
from tz_helpers import MADRID_TZ

DAILY_9, DAILY_21, MONDAYS = "0 9 * * *", "0 21 * * *", "0 9 * * 1"


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=MADRID_TZ)


@pytest.mark.parametrize("cron, due, reminder, now, expected", [
    (DAILY_21, "2026-12-24T21:00:00+01:00", "2026-12-24T20:00:00+00:00", "2026-12-24T00:25",
     ("2026-12-25T21:00:00+01:00", "2026-12-25T20:00:00+00:00")),
    (DAILY_9, "2026-12-24T09:00:00+01:00", "2026-12-24T08:00:00+00:00", "2026-12-24T08:50",
     ("2026-12-25T09:00:00+01:00", "2026-12-25T08:00:00+00:00")),
    ("0 13 * * *", "2026-12-24", None, "2026-12-24T10:00", ("2026-12-25", None)),       # date only, before 13:00
    (MONDAYS, "2026-12-28", None, "2026-12-24T10:00", ("2027-01-04", None)),             # days early
    (DAILY_9, None, "2026-12-24T08:00:00+00:00", "2026-12-24T00:25", ("2026-12-25", "2026-12-25T08:00:00+00:00")),
    (DAILY_9, "2028-12-24", None, "2026-12-24T10:00", ("2028-12-25", None)),             # far ahead: no step cap
])
def test_ticked_early_the_next_one_is_after_the_one_ticked(cron, due, reminder, now, expected) -> None:
    assert next_occurrence_fields(cron, orig_due=due, orig_reminder=reminder, now=_at(now), tz=MADRID_TZ) == expected


@pytest.mark.parametrize("due, now, expected", [
    ("2026-12-21T21:00:00+01:00", "2026-12-24T00:25", "2026-12-24T21:00:00+01:00"),   # days late: today's still comes
    ("2026-12-23T21:00:00+01:00", "2026-12-23T21:30", "2026-12-24T21:00:00+01:00"),   # just after its time
])
def test_ticked_late_the_next_one_is_the_first_still_ahead(due, now, expected) -> None:
    found, _ = next_occurrence_fields(DAILY_21, orig_due=due, orig_reminder=None, now=_at(now), tz=MADRID_TZ)
    assert found == expected


async def test_ticking_todays_task_early_leaves_nothing_open_for_that_day() -> None:
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    tasks = TaskService(TaskStore(cfg), EventHub(cfg))
    # far enough ahead that the test's real clock is always "early"
    task = await tasks.add(user.id, TaskDraft(title="Water the plants", due_date="2099-12-24T21:00:00+01:00", recurring=DAILY_21))
    done = await tasks.complete(user.id, task.id)
    assert done is not None and done.next is not None
    assert (done.next.due_date or "")[:10] == "2099-12-25"
