"""What ``web_search`` asks before the browser (research A): the cache, then the engine chain.

``WebSearcher.find`` returns the cached results, else the chain's (and stores them), else ``()``, and the tool
runner then falls back to the browser path. ``default_searcher`` is the gateway's one instance: its engines run
only on a real (keeper) desk, so the tests and the scripted E2E, whose desk is fake, never reach the web."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Awaitable, Callable

from roost.config import load_config
from roost.research.cache import SearchCache
from roost.research.engines import chain_search
from roost.research.results import SearchResult
from roost.research.search import SearchArgs

EngineSearch = Callable[[SearchArgs], Awaitable[tuple[SearchResult, ...]]]
_REAL_DESK = "keeper"


@dataclass(frozen=True)
class WebSearcher:
    engines: EngineSearch | None
    cache: SearchCache

    async def find(self, user_id: str, args: SearchArgs) -> tuple[SearchResult, ...]:
        """The cache's results, else the engines' (remembered), else nothing."""
        cached = self.cache.get(user_id, args)
        if cached is not None:
            return cached
        if self.engines is None:
            return ()
        results = await self.engines(args)
        self.cache.put(user_id, args, results)
        return results

    def remember(self, user_id: str, args: SearchArgs, results: tuple[SearchResult, ...]) -> None:
        """The browser path's results join the cache too."""
        self.cache.put(user_id, args, results)


def engines_on() -> bool:
    """Engines run only with a real desk; a fake desk (tests, the E2E) keeps the browser path alone."""
    return load_config().desk_mode == _REAL_DESK


@lru_cache(maxsize=1)
def default_searcher() -> WebSearcher:
    return WebSearcher(engines=chain_search if engines_on() else None, cache=SearchCache())
