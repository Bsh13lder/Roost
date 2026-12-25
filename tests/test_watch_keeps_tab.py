"""Owner, 2026-12-01 ("smooth like Grok"): Gela's WhatsApp page watch, every five minutes, left WhatsApp in front of
the computer, over the Wizz Air sign-in the owner was about to answer. A watch check now puts the tab that was in
front back once it has read its page; a tab that is gone, or a desk that can't list tabs, is left as it is.

2026-12-02: with no WhatsApp tab open, the check loaded WhatsApp into the bot's own tab, over the Wizz Air sign-in
page its card was waiting on. A check never loads its page over the bot's tab: it uses a tab that already shows its
page, else a tab of its own (kept for a site's front page, so the next check reuses it; closed after reading a deeper
address, so tabs don't pile up). A blank bot tab is simply used."""

from __future__ import annotations

from urllib.parse import urlsplit

from roost.desk import DeskUnavailable, PageText
from roost.desk.tabs import TabView
from roost.routines.watch import WatchChecker
from roost.routines.watch_models import Watch

CHATS = "https://web.whatsapp.com/"
WIZZ = "https://wizzair.com/en-gb#/login"
_WATCH = Watch(url=CHATS, part="", every_min=5)


class _Desk:
    """Like the real browser: ``open_page`` loads the address into the bot's own tab, except a site's front page
    that a tab already shows, which is brought up instead."""

    def __init__(self, open_: dict[str, str] | None = None, *, mine: str = "WIZZ", tabs_fail: bool = False) -> None:
        self._open = dict(open_ if open_ is not None else {"WIZZ": WIZZ, "CHATS": CHATS})
        self.mine = mine
        self.switched: list[str] = []
        self.made: list[str] = []
        self.closed: list[str] = []
        self._tabs_fail = tabs_fail

    async def tabs(self):
        if self._tabs_fail:
            raise DeskUnavailable("no screen")
        return tuple(TabView(i, tid, url, "", tid == self.mine) for i, (tid, url) in enumerate(self._open.items(), 1))

    async def switch_tab(self, target_id: str) -> None:
        self.switched.append(target_id)
        self.mine = target_id

    async def new_tab(self) -> str:
        tid = f"NEW{len(self.made) + 1}"
        self.made.append(tid)
        self._open[tid] = "about:blank"
        self.mine = tid
        return tid

    async def close_tab(self, target_id: str) -> str:
        self.closed.append(target_id)
        del self._open[target_id]
        if self.mine == target_id:
            self.mine = next(iter(self._open))
        return "closed"

    async def open_page(self, url: str) -> PageText:
        front = urlsplit(url).path in ("", "/")
        same = [tid for tid, u in self._open.items() if urlsplit(u).hostname == urlsplit(url).hostname]
        if front and same:
            self.mine = same[0]
        else:
            self._open[self.mine] = url
        return PageText(url=url, title="page", text="chats", truncated=False)

    def page(self):
        return None


def _checker() -> WatchChecker:
    return WatchChecker(config=None, bots=None, routines=None, runs=None, snapshots=None, launcher=None, turns=None,
                        desks=None)


async def test_the_tab_that_was_in_front_comes_back_after_the_check():
    desk = _Desk()
    read = await _checker()._read(desk, _WATCH)
    assert read.part is not None
    assert desk.mine == "WIZZ" and desk.switched[-1] == "WIZZ"
    assert desk._open["WIZZ"] == WIZZ and desk.made == []


async def test_a_watch_already_in_front_switches_nothing():
    desk = _Desk(mine="CHATS")
    await _checker()._read(desk, _WATCH)
    assert desk.switched == [] and desk.made == []


async def test_a_desk_that_cannot_list_tabs_is_left_as_it_is():
    desk = _Desk(tabs_fail=True)
    read = await _checker()._read(desk, _WATCH)
    assert read.part is not None and desk.switched == []


async def test_with_no_tab_on_the_site_the_check_never_loads_over_the_bots_tab():
    desk = _Desk({"WIZZ": WIZZ})
    read = await _checker()._read(desk, _WATCH)
    assert read.part is not None
    assert desk._open["WIZZ"] == WIZZ, "the bot's sign-in page is still there"
    assert desk.mine == "WIZZ"
    assert desk.made == ["NEW1"] and desk._open["NEW1"] == CHATS and desk.closed == []   # kept for the next check


async def test_the_next_check_reuses_that_tab():
    desk = _Desk({"WIZZ": WIZZ})
    await _checker()._read(desk, _WATCH)
    await _checker()._read(desk, _WATCH)
    assert desk.made == ["NEW1"] and desk._open["WIZZ"] == WIZZ and desk.mine == "WIZZ"


async def test_a_deeper_address_is_read_in_its_own_tab_and_the_tab_is_closed():
    desk = _Desk({"WIZZ": WIZZ})
    deep = Watch(url="https://shop.example.com/item/42", part="", every_min=5)
    await _checker()._read(desk, deep)
    assert desk._open == {"WIZZ": WIZZ} and desk.closed == ["NEW1"] and desk.mine == "WIZZ"


async def test_a_blank_bot_tab_is_simply_used():
    desk = _Desk({"BLANK": "about:blank"}, mine="BLANK")
    await _checker()._read(desk, _WATCH)
    assert desk.made == [] and desk._open["BLANK"] == CHATS
