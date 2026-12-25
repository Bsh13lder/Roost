"""New tabs a run's clicks open (Gigs, owner 2026-11-15: "Buy Connects" opened a new tab, the bot kept working in
the old one, and "A new tab opened" came back on every look).

The browser guards keep a new tab on the fence or a sign-in host (``kept_targets`` / ``kept_tab_ids``). Each kept
tab is told to the bot once, and a click or key that opened one moves the bot onto the newest at once, so its
next glance reads the page the click meant."""

from __future__ import annotations

import logging
from typing import Any

from roost.desk import DeskAsleep, DeskUnavailable
from roost.desk.cdp import CdpClientError

logger = logging.getLogger(__name__)

FOLLOWING_TOOLS = frozenset({"click", "press_key"})


class NewTabs:
    def __init__(self) -> None:
        self._told = 0

    def fresh(self, guards: Any) -> tuple[tuple[str, str], ...]:
        """The kept tabs not told yet, oldest first, as (target id or "", address)."""
        urls = tuple(guards.kept_targets()) if hasattr(guards, "kept_targets") else ()
        ids = tuple(guards.kept_tab_ids()) if hasattr(guards, "kept_tab_ids") else ()
        padded = (*ids, *("",) * (len(urls) - len(ids)))
        return tuple(zip(padded, urls))[self._told:]

    def mark_told(self, guards: Any) -> None:
        self._told = len(guards.kept_targets()) if hasattr(guards, "kept_targets") else 0

    async def follow(self, desk: Any, guards: Any, tool: str) -> str:
        """After a click or key: switch onto the newest tab it opened and return its address, else ""."""
        if guards is None or tool not in FOLLOWING_TOOLS:
            return ""
        target = next(((tid, url) for tid, url in reversed(self.fresh(guards)) if tid), None)
        if target is None:
            return ""
        try:
            await desk.switch_tab(target[0])
        except (DeskAsleep, DeskUnavailable, CdpClientError):
            logger.info("a new tab a click opened could not be brought up", exc_info=True)
            return ""                    # the usual "A new tab opened" line tells the bot instead
        self.mark_told(guards)
        return target[1]
