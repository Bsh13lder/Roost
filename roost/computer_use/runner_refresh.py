"""A refused act that shows the page as it is now (part of ``ComputerUse``).

Owner, 2026-12-01 ("smooth like Grok") and 2026-12-25 ("it gets stuck much more often"): a number that no longer
names its control, a miss and a "Look first" used to send the bot off for a look of its own, so one slip cost three
model steps. The refusal now ends with a text-only look, numbered again. Nothing is clicked or typed here, and the next act
is resolved and judged on the live page as always. After you had the computer (``TAKEN_TEXT``), while you hold it, on
the desktop or when the browser doesn't answer, the short sentence stays."""

from __future__ import annotations

from roost.computer_use import session as loop
from roost.computer_use.covered import point_miss_text
from roost.computer_use.look import glance
from roost.computer_use.outcome import CuOutcome
from roost.desk import DeskAsleep, DeskUnavailable
from roost.desk.cdp import CdpClientError

REFRESHED_TEXT = "I looked again for you. What the page shows now (act on these numbers, no look needed):"


class NoTyped:
    """``look`` reads the expect line only: whether a field still holds what was typed needs an in-page compare
    that isn't built yet, and a wrong "no" would make the bot type again."""

    def __init__(self, expect: str) -> None:
        self.expect = expect
        self.typed: dict[str, str] = {}


class RefreshedRefusal:
    async def _refused_with_glance(self, why: str, *, point: tuple[int, int] | None = None) -> CuOutcome:
        """``point``: a click that hit nothing there; its sentence names the nearest control by its new number."""
        seen = await glance(self._desk.page(), NoTyped(self.state.expect))
        self.state = loop.after_glance(self.state)
        self._image, self._marks = None, seen.marks
        why = why if point is None else point_miss_text(point, seen.marks)
        return CuOutcome(f"{why}\n{REFRESHED_TEXT}\n{seen.text}", block=seen.block, url=seen.url, looked=True)

    async def _look_first(self) -> CuOutcome:
        """An act on a stale view: "Look first" with that look, when the bot's own browser is in front."""
        short = CuOutcome(loop.LOOK_FIRST_TEXT)
        if self._held():
            return short
        try:
            if (await self._desk.front_window()).kind != "brave" or await self._arm() is not None:
                return short
            await self._ready()
            self.state = loop.forget_look(self.state)
            return await self._refused_with_glance(loop.LOOK_FIRST_TEXT)
        except (DeskAsleep, DeskUnavailable, CdpClientError):
            return short
