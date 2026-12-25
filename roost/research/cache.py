"""web_search's cache (research A): the same search by the same user within ``WEB_SEARCH_CACHE_TTL_S`` reads its
earlier results instead of asking the engines again. In memory, per gateway process; at most ``WEB_SEARCH_CACHE_MAX``
entries, the oldest dropped first. A cached answer is still page text: the caller taints the run and widens the
link scope exactly as for a fresh one."""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

from roost.constants import WEB_SEARCH_CACHE_MAX, WEB_SEARCH_CACHE_TTL_S
from roost.research.results import SearchResult
from roost.research.search import SearchArgs

CacheKey = tuple[str, str, int, str | None, str | None]


@dataclass(frozen=True)
class _Entry:
    results: tuple[SearchResult, ...]
    stored_at: float


def cache_key(user_id: str, args: SearchArgs) -> CacheKey:
    return (user_id, args.query.casefold(), args.page, args.site, args.time)


class SearchCache:
    """Results by (user, query, page, site, time) for a while. Only this object holds the dict."""

    def __init__(self, *, ttl_s: float = WEB_SEARCH_CACHE_TTL_S, max_entries: int = WEB_SEARCH_CACHE_MAX,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl_s = ttl_s
        self._max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[CacheKey, _Entry] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, user_id: str, args: SearchArgs) -> tuple[SearchResult, ...] | None:
        """The results stored for this search, or ``None`` when there are none or they are too old."""
        key = cache_key(user_id, args)
        entry = self._entries.get(key)
        if entry is None:
            return None
        if self._clock() - entry.stored_at > self._ttl_s:
            self._entries.pop(key, None)
            return None
        return entry.results

    def put(self, user_id: str, args: SearchArgs, results: tuple[SearchResult, ...]) -> None:
        """Stores a search's results (nothing for an empty answer, so a failed search is tried again)."""
        if not results:
            return
        key = cache_key(user_id, args)
        self._entries.pop(key, None)
        self._entries[key] = _Entry(results=tuple(results), stored_at=self._clock())
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
