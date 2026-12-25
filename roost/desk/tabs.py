"""A bot's browser tabs as it sees them (B1, owner decision 2026-10-23; ``docs/plans/2026-10-23-roost-tabs-signin-flow.md``).

``TabView`` is one page tab: its number (from 1, in ``Target.getTargets`` order), its target id, address and title,
and whether it is the bot's own tab. ``tab_views`` builds them; the desks list, switch and close tabs with them
(``DeskBrowserPage.tab_list`` / ``attach_tab`` / ``close_tab``, and the fake in ``roost/desk/fake_tabs.py``)."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

from roost.desk import DeskAsleep, DeskUnavailable
from roost.desk.cdp import CdpClientError
from roost.desk.stuck import host_of_url

logger = logging.getLogger(__name__)

CloseResult = Literal["closed", "blanked"]
BLANK = "about:blank"


@dataclass(frozen=True)
class TabView:
    index: int
    target_id: str
    url: str
    title: str
    mine: bool

    @property
    def host(self) -> str:
        return host_of_url(self.url)


def tab_views(tabs: Iterable[tuple[str, str, str]], own_target: str | None) -> tuple[TabView, ...]:
    """``(target id, url, title)`` triples, in order, as numbered views; ``own_target`` is the bot's tab."""
    return tuple(TabView(number, target_id, url, title, target_id == own_target)
                 for number, (target_id, url, title) in enumerate(tabs, start=1))


def tab_for_site(tabs: Iterable[TabView], url: str) -> TabView | None:
    """Owner, 2026-10-27 ("be aware which tab he used"): opening a site's front page that a tab already shows
    goes to that tab (the bot's own first), so WhatsApp isn't loaded again. A deeper address always navigates."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = host_of_url(url)
    if not host or parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    same = [tab for tab in tabs if tab.host == host]
    return next((tab for tab in same if tab.mine), same[0] if same else None)


async def bring_up_site_tab(desk: Any, host: str) -> bool:
    """Owner, 2026-12-01: the bot's tab on ``host`` (its own first) comes to the front; True when one did. A routine
    may have brought another tab up while a card waited. A desk that can't list or switch tabs leaves things as they
    are (False); the caller then checks the page in front as before."""
    try:
        same = [tab for tab in await desk.tabs() if tab.host.lower() == host.lower()]
        if not same:
            return False
        await desk.switch_tab(next((tab for tab in same if tab.mine), same[0]).target_id)
    except (DeskUnavailable, DeskAsleep, CdpClientError, ValueError) as exc:
        logger.info("the %s tab was not brought up: %s", host, type(exc).__name__)
        return False
    return True


async def bring_up_page_tab(desk: Any, url: str) -> bool:
    """Owner, 2026-12-24: the tab that still shows exactly this address (a ``#fragment`` aside; the bot's own first)
    comes to the front; True when one did. A desk that can't list or switch tabs: False."""
    address = url.split("#", 1)[0]
    try:
        same = [tab for tab in await desk.tabs() if tab.url.split("#", 1)[0] == address]
        if not address or not same:
            return False
        await desk.switch_tab(next((tab for tab in same if tab.mine), same[0]).target_id)
    except (DeskUnavailable, DeskAsleep, CdpClientError, ValueError) as exc:
        logger.info("the card's tab was not brought up: %s", type(exc).__name__)
        return False
    return True


async def front_tab_id(desk: Any) -> str | None:
    """The bot's tab now (the one in front); None when the desk can't list its tabs."""
    try:
        return next((tab.target_id for tab in await desk.tabs() if tab.mine), None)
    except (DeskUnavailable, DeskAsleep, CdpClientError, ValueError, AttributeError) as exc:
        logger.info("the front tab was not read: %s", type(exc).__name__)
        return None


async def put_back_tab(desk: Any, target_id: str | None) -> None:
    """Owner, 2026-12-01: a background check (a page watch) puts back the tab that was in front before it, when that
    tab is still open and another one is in front now. Never raises."""
    if target_id is None:
        return
    try:
        tabs = await desk.tabs()
        if any(tab.target_id == target_id for tab in tabs) and not any(tab.mine and tab.target_id == target_id
                                                                        for tab in tabs):
            await desk.switch_tab(target_id)
    except (DeskUnavailable, DeskAsleep, CdpClientError, ValueError) as exc:
        logger.info("the earlier tab was not put back: %s", type(exc).__name__)


async def watch_tab(desk: Any, url: str) -> str | None:
    """Owner, 2026-12-02: a page watch check gets a tab of its own instead of loading its page over the bot's tab (a
    WhatsApp check had replaced the Wizz Air sign-in page a card was waiting on). A tab that already shows the site's
    front page is used as before (``open_page`` brings it up), and a blank bot tab is simply used. Otherwise a new tab
    becomes the bot's tab for the check. Returns that new tab's id when the caller should close it after reading (a
    deeper address, so tabs don't pile up); a front page's tab is kept so the next check reuses it. A desk that can't
    list or make tabs is left as it is (None)."""
    try:
        tabs = await desk.tabs()
        if tab_for_site(tabs, url) is not None or all(tab.url in ("", BLANK) for tab in tabs if tab.mine):
            return None
        made = await desk.new_tab()
    except (DeskUnavailable, DeskAsleep, CdpClientError, ValueError, AttributeError) as exc:
        logger.info("the watch got no tab of its own: %s", type(exc).__name__)
        return None
    parts = urlsplit(url)
    return None if parts.path in ("", "/") and not parts.query else made


async def open_in_new_tab(desk: Any, url: str) -> None:
    """Owner, 2026-12-02: load ``url`` in a fresh tab (a sign-in card's own page whose tab is gone), never over the
    tab in front. A desk that can't make tabs loads it as before."""
    try:
        await desk.new_tab()
    except (DeskUnavailable, DeskAsleep, CdpClientError, AttributeError) as exc:
        logger.info("no new tab for the page: %s", type(exc).__name__)
    await desk.open_page(url)
