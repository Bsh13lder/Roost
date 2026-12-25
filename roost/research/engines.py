"""The engine chain (research A, 2026-11-11): ``web_search`` asks ddgs's search engines one after another, in the
gateway process, before it falls back to the browser path.

``chain_search`` tries ``WEB_SEARCH_BACKENDS`` in order and the first backend that answers with at least one result
wins. Each call is ddgs's synchronous ``text`` run in a thread under ``WEB_SEARCH_ENGINE_TIMEOUT_S``; an error, an
empty answer or a timeout means the next backend, and nothing more is tried once ``WEB_SEARCH_ENGINES_BUDGET_S``
is spent. ddgs gets only the engine query and the fixed options, never anything else from the run. A thread whose
backend outlives its timeout finishes on its own and its answer is dropped. A result keeps only a plain http(s)
address that is not a search engine's own (``result_url``), like the browser path."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Iterable

from roost.constants import (
    WEB_SEARCH_BACKENDS, WEB_SEARCH_ENGINE_TIMEOUT_S, WEB_SEARCH_ENGINES_BUDGET_S, WEB_SEARCH_MAX_RESULTS,
    WEB_SEARCH_REGION, WEB_SEARCH_SAFESEARCH, WEB_SEARCH_SNIPPET_MAX, WEB_SEARCH_TIMES, WEB_SEARCH_TITLE_MAX,
)
from roost.research.results import SearchResult, result_url
from roost.research.search import SearchArgs, dedupe_results, engine_query

logger = logging.getLogger(__name__)

EngineCall = Callable[[str, SearchArgs], list[dict[str, Any]]]
_TEXT_CATEGORY = "text"


def available_backends() -> tuple[str, ...]:
    """``WEB_SEARCH_BACKENDS`` kept to the engines the installed ddgs offers for text, in our order."""
    try:
        from ddgs.engines import ENGINES
    except Exception:   # ddgs missing or broken: the chain is empty and the browser path answers
        logger.warning("ddgs is not importable; web_search keeps the browser path", exc_info=True)
        return ()
    offered = ENGINES.get(_TEXT_CATEGORY, {})
    return tuple(name for name in WEB_SEARCH_BACKENDS if name in offered)


def ddgs_text(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
    """One backend's raw answer from ddgs (synchronous; run in a thread). Only the query and fixed options go out."""
    from ddgs import DDGS

    with DDGS(timeout=int(WEB_SEARCH_ENGINE_TIMEOUT_S)) as engines:
        return engines.text(
            engine_query(args), region=WEB_SEARCH_REGION, safesearch=WEB_SEARCH_SAFESEARCH,
            timelimit=WEB_SEARCH_TIMES[args.time] if args.time else None, max_results=WEB_SEARCH_MAX_RESULTS,
            page=args.page, backend=backend,
        )


def _plain(value: Any, limit: int) -> str:
    words = " ".join(value.split()) if isinstance(value, str) else ""
    return words if len(words) <= limit else words[:limit].rstrip() + "…"


def map_results(raw: Iterable[dict[str, Any]]) -> tuple[SearchResult, ...]:
    """ddgs's dicts (``title``, ``href``, ``body``) as results; one with no plain http(s) address is left out."""
    kept: list[SearchResult] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        href = item.get("href")
        url = result_url(href) if isinstance(href, str) else None
        if url is None:
            continue
        kept.append(SearchResult(title=_plain(item.get("title"), WEB_SEARCH_TITLE_MAX), url=url,
                                 snippet=_plain(item.get("body"), WEB_SEARCH_SNIPPET_MAX)))
    return dedupe_results(kept)


async def _one_backend(backend: str, args: SearchArgs, call: EngineCall, timeout: float) -> tuple[SearchResult, ...]:
    try:
        raw = await asyncio.wait_for(asyncio.to_thread(call, backend, args), timeout)
    except asyncio.TimeoutError:
        logger.info("web_search: backend %s timed out after %.0fs", backend, timeout)
        return ()
    except Exception as error:   # a rate limit, a parse error, no network: the next backend's turn
        logger.info("web_search: backend %s failed: %s", backend, type(error).__name__)
        return ()
    return map_results(raw if isinstance(raw, list) else [])


async def chain_search(
    args: SearchArgs, *, call: EngineCall | None = None, backends: tuple[str, ...] | None = None,
    timeout: float = WEB_SEARCH_ENGINE_TIMEOUT_S, budget: float = WEB_SEARCH_ENGINES_BUDGET_S,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[SearchResult, ...]:
    """The first backend's results in chain order, or ``()`` when none answered within the budget."""
    engine_call = call or ddgs_text
    started = clock()
    for backend in (available_backends() if backends is None else backends):
        if clock() - started >= budget:
            logger.info("web_search: the engine budget is spent before %s", backend)
            break
        results = await _one_backend(backend, args, engine_call, timeout)
        if results:
            return results
    return ()
