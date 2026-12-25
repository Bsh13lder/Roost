"""The missed-runs note reads right for one run (owner's chats, 2026-12-19: "Missed 1 runs, 15:00 to 15:00")."""
from datetime import datetime, timezone

from roost.routines.texts import missed_note

AT = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc)


def test_one_missed_run_names_its_time_once() -> None:
    text = missed_note(1, AT, AT)
    assert text.startswith("Missed 1 run at ") and " to " not in text and "runs" not in text


def test_several_missed_runs_keep_the_range() -> None:
    assert missed_note(3, AT, AT.replace(hour=18)).startswith("Missed 3 runs, ")
