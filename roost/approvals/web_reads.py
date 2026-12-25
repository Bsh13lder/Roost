"""``WebReads``: runs an approved ``web_search`` or ``fetch_text`` outside any run (private names, task 7).

A web search or page read that carries a private name asks you first (``roost/privacy/exits.py``); your Allow on
that card, or Do it on such a kept skip, runs exactly the stored call through the bot's own browser, as the tool
runner would: the same search (cache, engines, then the browser's results page) or the same page fetch. The result
text is the approval result the bot reads; it is outside content, so it taints, and the addresses it names join the
link scope of the run that carries on (a search's results; a page and its links), as they would have in the run."""

from __future__ import annotations

import logging
from typing import Any

from roost.approvals.models import PendingCall, StepOutcome
from roost.desk import DeskAsleep, DeskBusy, DeskUnavailable
from roost.desk.url_policy import UrlBlocked
from roost.fetch_text.read import run_fetch_text
from roost.research.run_search import run_web_search
from roost.research.search import result_scope
from roost.research.searcher import WebSearcher, default_searcher
from roost.talk.link_scope import LinkScope

logger = logging.getLogger(__name__)

WEB_READ_TOOLS = frozenset({"web_search", "fetch_text"})
NOT_READ_TEXT = "It didn't run: the bot's computer couldn't reach the web just now."


async def _quiet(_: str) -> None:
    """No run to announce to: the card's own line says what happened."""


class WebReads:
    def __init__(self, bots: Any, desks: Any, searcher: WebSearcher | None = None) -> None:
        self._bots = bots
        self._desks = desks
        self._searcher = searcher

    async def run(self, user_id: str, bot_id: str, step: PendingCall) -> StepOutcome:
        """The stored call, through bot ``bot_id``'s own browser. Never raises for a desk that can't answer."""
        bot = await self._bots.get(user_id, bot_id)
        if bot is None or step.tool not in WEB_READ_TOOLS:
            return StepOutcome(False, NOT_READ_TEXT)
        desk = self._desks.for_bot(bot.id, bot.computer)
        try:
            if step.tool == "web_search":
                return await self._search(user_id, desk, dict(step.arguments))
            return await self._fetch(desk, dict(step.arguments))
        except (DeskAsleep, DeskBusy, DeskUnavailable, UrlBlocked) as exc:
            logger.warning("An approved %s of bot %s failed: %s", step.tool, bot_id, type(exc).__name__)
            return StepOutcome(False, NOT_READ_TEXT)

    async def _search(self, user_id: str, desk: Any, arguments: dict[str, Any]) -> StepOutcome:
        searcher = self._searcher or default_searcher()
        outcome = await run_web_search(desk, searcher, user_id, arguments, _quiet)
        read = bool(outcome.results) or outcome.page is not None
        return StepOutcome(True, outcome.text, tainted=read, scope=result_scope(outcome.results).as_tuple())

    @staticmethod
    async def _fetch(desk: Any, arguments: dict[str, Any]) -> StepOutcome:
        outcome = await run_fetch_text(desk, arguments, _quiet)
        if outcome.page is None:
            return StepOutcome(True, outcome.text)
        scope = LinkScope().with_page(outcome.page.url, outcome.page.text).merge(LinkScope.of(outcome.links))
        return StepOutcome(True, outcome.text, tainted=True, scope=scope.as_tuple())
