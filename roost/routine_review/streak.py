"""``SkipStreak``: how many calls in a row the routine reviewer skipped in one run (R3.2; pure).

A skip adds one; a change, or a committing act (a send, submit or the like), that really ran starts the count again
(typing or browsing does not, so type · skipped Send three times still ends the run); a read, a refusal or a parked call leaves it
as it was. ``ROUTINE_SKIP_STREAK_MAX`` in a row end a routine's run (``ToolRunner.halted``), and its Report says so."""

from __future__ import annotations

from dataclasses import dataclass

from roost.routine_review.constants import ROUTINE_SKIP_STREAK_MAX

SKIP_STREAK = "skip_streak"   # ``ToolRunner.halted`` / ``TurnResult.halted``: the run ended on a skip streak


@dataclass(frozen=True)
class SkipStreak:
    count: int = 0

    def after(self, *, skipped: bool, ran: bool) -> "SkipStreak":
        """The streak after one call: +1 on a skip, 0 on any call that ran, else unchanged."""
        if skipped:
            return SkipStreak(self.count + 1)
        return SkipStreak() if ran else self

    @property
    def ended(self) -> bool:
        return self.count >= ROUTINE_SKIP_STREAK_MAX
