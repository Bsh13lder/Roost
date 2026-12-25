"""D5 (owner decision 2026-10-23, "spamming tabs and not closing"): a run's tabs don't pile up.

``snapshot`` notes the tabs open when the run first reaches the browser (they are never closed: yours, or ones an
earlier run kept). ``trim`` runs after a screen act: past ``CU_RUN_TABS_MAX`` tabs it closes the oldest tab this
run opened that is not the bot's own. ``cleanup`` at the run's end closes every tab the run opened except the
bot's own. While you hold the computer nothing is closed. A browser that went away is never an error here: these
are tidy-ups, logged and dropped.

Owner, 2026-12-07 (Gigs's four tabs: "if he finishes, close; never the tabs I opened"): a ``BotTabs`` book remembers
the bot's own tabs across runs. ``cleanup`` also closes the ones earlier runs left behind (an old tab the bot moved
off), then notes the tab it ends on. A tab that was open before any run, or that you opened while you held the
computer, was never in the book, so it stays. The last tab is never closed."""

from __future__ import annotations

import logging
from typing import Any, Callable, Protocol

from roost.constants import CU_RUN_TABS_MAX
from roost.desk.tabs import TabView

logger = logging.getLogger(__name__)


class BotTabs(Protocol):
    def earlier(self) -> frozenset[str]: ...
    def keep(self, ids: frozenset[str]) -> None: ...


class _NoBook:
    def earlier(self) -> frozenset[str]:
        return frozenset()

    def keep(self, ids: frozenset[str]) -> None:
        return None


class RunTabs:
    def __init__(self, desk: Any, *, held: Callable[[], bool], book: BotTabs | None = None) -> None:
        self._desk = desk
        self._held = held
        self._book: BotTabs = book if book is not None else _NoBook()
        self._before: frozenset[str] | None = None
        self._opened: tuple[str, ...] = ()        # the run's own tabs, oldest first
        self._left: frozenset[str] = frozenset()  # tabs this run must not close (``leave``)

    async def snapshot(self) -> None:
        if self._before is not None:
            return
        views = await self._views()
        if views is not None:
            self._before = frozenset(view.target_id for view in views)

    async def trim(self) -> None:
        views = await self._open_views()
        if views is None or len(views) <= CU_RUN_TABS_MAX:
            return
        spare = [target for target in self._opened if target in self._closable(views)]
        for target in spare[: len(views) - CU_RUN_TABS_MAX]:
            await self._close(target)

    def leave(self, target_id: str | None) -> None:
        """A late Yes took the front from this tab (2026-12-24): it may hold unsaved work, so it is never closed."""
        self._left = self._left | {target_id} if target_id else self._left

    async def cleanup(self) -> None:
        views = await self._open_views()
        if views is None:
            return
        earlier = self._book.earlier()
        doomed = [v.target_id for v in views
                  if not v.mine and v.target_id not in self._left
                  and (v.target_id in earlier or v.target_id in self._closable(views))]
        doomed = doomed[: len(views) - 1]            # never the last tab
        for target in doomed:
            await self._close(target)
        self._book.keep(frozenset(v.target_id for v in views if v.mine))

    async def _open_views(self) -> tuple[TabView, ...] | None:
        """The tabs now, the run's new ones noted in order; None when nothing may or can be closed."""
        if self._before is None or self._held():
            return None
        views = await self._views()
        if views is None:
            return None
        seen = set(self._opened)
        fresh = tuple(v.target_id for v in views if v.target_id not in self._before and v.target_id not in seen)
        self._opened = (*self._opened, *fresh)
        return views

    def _closable(self, views: tuple[TabView, ...]) -> list[str]:
        before = self._before or frozenset()
        return [v.target_id for v in views if v.target_id not in before and not v.mine]

    async def _views(self) -> tuple[TabView, ...] | None:
        """The tabs, or None. With no Brave window it lists nothing: a listing speaks DevTools, which would
        start a Brave the bot closed."""
        try:
            if not await self._desk.browser_windows():
                return None
            return tuple(await self._desk.tabs())
        except Exception:
            logger.info("the run's tabs could not be listed", exc_info=True)
            return None

    async def _close(self, target_id: str) -> None:
        try:
            await self._desk.close_tab(target_id)
        except Exception:
            logger.info("a tab the run opened could not be closed", exc_info=True)
