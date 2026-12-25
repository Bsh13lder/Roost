"""``web_search`` for a run (research A): the cache, then the engine chain (the browser keeps its page), then the
fixed search host's results read like a page in the bot's own browser. The runner applies the outcome: the results
taint the run and each result's host joins the link scope so ``open_page`` may open it; a browser page is noted
as the run's last page. Desk errors (blocked, busy, unavailable) propagate to the runner, which words them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

from roost.desk import PageText
from roost.research.results import SearchResult, parse_results
from roost.research.search import (
    NO_MORE_PAGES_TEXT, SEARCH_ACTIVITY, fallback_url, search_args, wrap_results,
)
from roost.research.searcher import WebSearcher


@dataclass(frozen=True)
class SearchOutcome:
    text: str
    results: tuple[SearchResult, ...] = ()
    page: PageText | None = None    # the browser's results page, when the browser path answered


async def run_web_search(desk: Any, searcher: WebSearcher, user_id: str, arguments: dict[str, Any],
                         announce: Callable[[str], Awaitable[None]]) -> SearchOutcome:
    args = search_args(arguments)
    if isinstance(args, str):
        return SearchOutcome(args)
    await announce(SEARCH_ACTIVITY)
    results = await searcher.find(user_id, args)
    if results:
        return SearchOutcome(wrap_results(args.query, results, page=args.page), results)
    if args.page > 1:   # the browser path has one page: never the first page again as "page 2"
        return SearchOutcome(NO_MORE_PAGES_TEXT)
    found = await desk.search_page(fallback_url(args))
    results = parse_results(found.html)
    searcher.remember(user_id, args, results)
    return SearchOutcome(wrap_results(args.query, results), results, page=replace(found.page, text=""))
