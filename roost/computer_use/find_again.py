"""An Allow given late still counts (owner, 2026-12-24): the card's page comes back first, then its button.

A card may wait for hours. Meanwhile a routine moves the bot's browser on, or the page shifts a little, and the Yes ran
into "The page changed after you said yes". Now, when the stored control is not where the card saw it:

1. the tab that still shows the card's page comes to the front (any act: it is the page the card was made on);
2. else the page is opened again in a tab of its own (``AGAIN_REOPEN``);
3. then the button is taken where it stands now, when it is the only one like it on the whole page and the words around
   it are the same (``AGAIN_HERE`` and ``AGAIN_REOPEN``).

Where 2 and 3 are allowed is settled when the card is made (``again_for``) and frozen in its resolution: a click only,
on a button with a name that was the only one like it. Never a send, submit, accept, delete, account or card-money
step, nor a button Roost can't read whose words need your card (``careful_words``). A purchase, a dialog's button, and
a page anyone had clicked or typed on are never loaded again (what was picked or typed there would be lost). The
address, the button's words and make-up, every price and the words around it must still match; anything else asks
again, as before, with the tab that was in front put back. A tab the run finds in front is never closed by it."""

from __future__ import annotations

import logging
from typing import Any

from roost.approvals.models import DraftBox
from roost.computer_use.careful_words import needs_your_card
from roost.computer_use.commit_words import commit_class, shown_words
from roost.computer_use.marks import same_page
from roost.computer_use.models import ActResolution, PageTarget, alike, differs
from roost.constants import SIGN_IN_REOPEN_READY_S
from roost.desk import DeskBusy
from roost.desk.page_again import PageUse
from roost.desk.tabs import bring_up_page_tab, front_tab_id, open_in_new_tab, put_back_tab
from roost.desk.url_policy import UrlBlocked
from roost.talk.new_site import askable_url

AGAIN_HERE = "here"            # on its own page, wherever it stands now
AGAIN_REOPEN = "reopen"        # and the page may be opened again
_AGAIN = frozenset({AGAIN_HERE, AGAIN_REOPEN})
_CLASSES = frozenset({"browsing", "consent", "unknown", "spend"})
_SPEND, _UNKNOWN = "spend", "unknown"
_CARD_MONEY = "card"
_PLACE = "place"               # ``differs``: only its position
logger = logging.getLogger(__name__)


def pays_by_card(target: PageTarget | None) -> bool:
    """The Pay card's own button: its page is never swapped under the card Roost just typed."""
    return target is not None and (target.money == _CARD_MONEY or target.form_has_card)


async def only_one(page: Any, stored: PageTarget) -> PageTarget | None:
    """The one control like ``stored`` on the whole page, in view or not; None when there is none or several."""
    found = [live for live in await page.everywhere()
             if alike(stored, live) and commit_class(live) == commit_class(stored)]
    return found[0] if len(found) == 1 else None


def unused(use: PageUse, last_input: tuple[float, int] | None, epoch: int) -> bool:
    """Nobody clicked or typed on this document: the browser says so, or it loaded after this run's last input
    (``last_input``: the browser's clock and the control epoch then) with the computer in the bot's hands since."""
    if use.filled:
        return False
    return not use.active or (last_input is not None and last_input[1] == epoch and use.loaded_at > last_input[0])


async def again_for(page: Any, r: ActResolution, *, aimed: bool, clean: bool) -> str:
    """What a late Yes may do for this click: ``AGAIN_REOPEN``, ``AGAIN_HERE`` or "" (only where the card saw it).
    ``aimed``: the bot named the control, not a point; ``clean``: nobody used this page yet."""
    target = r.target
    if r.tool != "click" or not aimed or target is None or r.commit not in _CLASSES or r.refusal:
        return ""
    if pays_by_card(target) or not shown_words(target) or (r.commit == _UNKNOWN and needs_your_card(target)):
        return ""
    if await only_one(page, target) is None:
        return ""
    if not clean or r.commit == _SPEND or target.in_dialog or askable_url(r.url) is None:
        return AGAIN_HERE
    return AGAIN_REOPEN


class FindAgain:
    """Mixed into ``ComputerUse``: every attribute it reads is the runner's."""

    _last_input: tuple[float, int] | None = None    # the browser's clock and the control epoch at this run's last input

    async def _found_again(self, tool: str, args: Any, stored: ActResolution,
                           fresh: ActResolution) -> ActResolution | None:
        """The card's control when ``fresh`` is not it: on its page brought back, or where it stands now. None: it
        differs, so nothing is clicked. Every miss logs one fixed word, never the page's."""
        self._require_hands()
        front, why = await front_tab_id(self._desk), differs(stored, fresh)
        if not pays_by_card(stored.target) and not same_page(stored.url, await self._desk.page().url()):
            self._run_tabs.leave(front)                  # it may hold work of its own: this re-run never closes it
            if await self._tab_again(stored):
                fresh = await self.resolve(tool, args, pinned=stored.target)
                why = differs(stored, fresh)
                if not why:
                    return fresh
            else:
                await self._open_again(stored)
        if stored.again in _AGAIN and stored.target is not None:
            now = await self._where_now(tool, args, stored)      # never the words' first match: the only one like it
            if now is not None and differs(stored, now) in ("", _PLACE):
                return now
        logger.info("An approved %s of bot %s did not match: %s", tool, self._run.bot_id, why)
        if not self._held():
            await put_back_tab(self._desk, front)
        return None

    async def _tab_again(self, stored: ActResolution) -> bool:
        """The tab that still shows the card's page is in front."""
        self._require_hands()
        if not await bring_up_page_tab(self._desk, stored.url):
            return False
        await self._settled()
        return True

    async def _open_again(self, stored: ActResolution) -> None:
        """The card's page, opened in a new tab when the card allows it. Your Yes was to this very site."""
        url = askable_url(stored.url) if stored.again == AGAIN_REOPEN else None
        if url is None:
            return
        self._require_hands()
        await self.allow_site(stored.host)
        try:
            await open_in_new_tab(self._desk, url)
        except (DeskBusy, UrlBlocked) as exc:
            logger.info("The card's page was not opened again for bot %s: %s", self._run.bot_id, type(exc).__name__)
            return
        await self._settled()

    async def _settled(self) -> None:
        await self._ready(SIGN_IN_REOPEN_READY_S)
        self._require_hands()

    async def _where_now(self, tool: str, args: Any, stored: ActResolution) -> ActResolution | None:
        page = self._desk.page()
        if not same_page(stored.url, await page.url()):
            return None
        found = await only_one(page, stored.target)
        if found is None or not stored.around or await page.around(found.node_id) != stored.around:
            return None
        live = await page.target_for(found.node_id)
        if live is None:
            self._require_hands()
            live = await page.target_for(found.node_id) if await page.bring_into_view(found.node_id) else None
        return await self.resolve(tool, args, aimed=live) if live is not None else None

    async def _note_input(self) -> None:
        """Before an input goes out: the browser's clock, so a page that loads later is known to be unused."""
        self._last_input = ((await self._desk.page().use()).now, self._epoch())

    async def _again(self, r: ActResolution, args: dict[str, Any], drafts: tuple[DraftBox, ...]) -> tuple[str, str]:
        """Frozen on the card: what a late Yes may do (``again_for``) and the words around the button."""
        page = self._desk.page()
        aimed = args.get("index") is not None or args.get("target") is not None
        if r.tool != "click" or not aimed or r.target is None:
            return "", ""
        clean = not drafts and unused(await page.use(), self._last_input, self._epoch())
        again = await again_for(page, r, aimed=aimed, clean=clean)
        words = await page.around(r.target.node_id) if again else ""
        return (again, words) if words else ("", "")
