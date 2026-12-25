"""web_search's words and pure parts (A3, research A): the arguments, the fixed search address, the escaped results
and the scope.

The query is the model's, so it only ever lands in a search engine's query (``engine_query``) or the query string
of ``WEB_SEARCH_URL`` (``quote_plus``); the address is never the model's. ``site`` is checked as a bare host and
``time`` as one of ``WEB_SEARCH_TIMES``. The results are page text: escaped and wrapped as ``<untrusted_page>`` like
any page. ``result_scope`` gives each result's own address and its whole host (a ``host:`` entry), so a guarded run
may open a result and other pages on that site, and nothing else the results merely mention."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any, Iterable
from urllib.parse import quote_plus, urlsplit

from roost.constants import (
    WEB_SEARCH_MAX_RESULTS, WEB_SEARCH_PAGE_MAX, WEB_SEARCH_QUERY_MAX, WEB_SEARCH_SITE_MAX, WEB_SEARCH_TIMES,
    WEB_SEARCH_URL,
)
from roost.research.results import SearchResult
from roost.talk.link_scope import HOST_PREFIX, LinkScope

BAD_QUERY_TEXT = f"Refused: web_search needs a query of 1 to {WEB_SEARCH_QUERY_MAX} characters."
BAD_PAGE_TEXT = f"Refused: web_search's page is a number from 1 to {WEB_SEARCH_PAGE_MAX}."
BAD_SITE_TEXT = "Refused: web_search's site is one host name such as example.com."
BAD_TIME_TEXT = f"Refused: web_search's time is one of {', '.join(WEB_SEARCH_TIMES)}."
NO_RESULTS_TEXT = "No results. Try other words, or open a site you know with open_page."
NO_MORE_PAGES_TEXT = "No more pages right now. Try other words, or open the best result with open_page."
SEARCH_ACTIVITY = "searching the web"
_WWW = "www."
_HOST_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$")
_TIME_PARAM = "df"


@dataclass(frozen=True)
class SearchArgs:
    """One search as the model asked it, checked: the query, the page, a site to search within and a time window."""

    query: str
    page: int = 1
    site: str | None = None
    time: str | None = None


def search_query(arguments: dict[str, Any]) -> str | None:
    """The query with its spaces collapsed, or ``None`` when it is missing, empty or too long."""
    raw = arguments.get("query")
    if not isinstance(raw, str):
        return None
    query = " ".join(raw.split())
    return query if 0 < len(query) <= WEB_SEARCH_QUERY_MAX else None


def _page_of(raw: Any) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        return None
    try:
        page = int(raw)
    except ValueError:
        return None
    return page if 1 <= page <= WEB_SEARCH_PAGE_MAX else None


def site_host(raw: Any) -> str | None:
    """A bare host from ``raw`` (a host, or an address whose host is taken), lower case and without ``www.``;
    ``None`` for anything else (a port, a path on a bare host, a single label such as ``localhost``)."""
    if not isinstance(raw, str) or len(raw) > WEB_SEARCH_SITE_MAX + len("https://") + 64:
        return None
    text = raw.strip().lower()
    if "://" in text:
        try:
            parts = urlsplit(text)
        except ValueError:
            return None
        if parts.port is not None or parts.username is not None:
            return None
        text = parts.hostname or ""
    host = text[len(_WWW):] if text.startswith(_WWW) else text
    return host if _HOST_RE.match(host) else None


def search_args(arguments: dict[str, Any]) -> SearchArgs | str:
    """The checked arguments, or the refusal text that names the first bad one."""
    query = search_query(arguments)
    if query is None:
        return BAD_QUERY_TEXT
    page = 1 if arguments.get("page") is None else _page_of(arguments.get("page"))
    if page is None:
        return BAD_PAGE_TEXT
    site = None if arguments.get("site") in (None, "") else site_host(arguments.get("site"))
    if arguments.get("site") not in (None, "") and site is None:
        return BAD_SITE_TEXT
    time = arguments.get("time")
    if time not in (None, "") and time not in WEB_SEARCH_TIMES:
        return BAD_TIME_TEXT
    return SearchArgs(query=query, page=page, site=site, time=time or None)


def engine_query(args: SearchArgs) -> str:
    """The words an engine gets: the query, led by ``site:<host>`` when a site was asked."""
    return f"site:{args.site} {args.query}" if args.site else args.query


def search_url(query: str) -> str:
    return f"{WEB_SEARCH_URL}?q={quote_plus(query)}"


def fallback_url(args: SearchArgs) -> str:
    """The browser path's address for the same search: the site inside the query, the time as DuckDuckGo's ``df``."""
    url = search_url(engine_query(args))
    return f"{url}&{_TIME_PARAM}={WEB_SEARCH_TIMES[args.time]}" if args.time else url


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def wrap_results(query: str, results: Iterable[SearchResult], *, page: int = 1) -> str:
    """The numbered results (title, address, snippet), every part escaped, inside ``<untrusted_page>``."""
    which = f" (page {page})" if page > 1 else ""
    lines = [f"Search results for “{_esc(query)}”{which}:"]
    for number, result in enumerate(results, start=1):
        lines.append(f"{number}. {_esc(result.title)}\n   {_esc(result.url)}")
        if result.snippet:
            lines.append(f"   {_esc(result.snippet)}")
    if len(lines) == 1:
        lines.append(NO_RESULTS_TEXT)
    body = "\n".join(lines)
    return f'<untrusted_page url="{_esc(search_url(query))}">{body}</untrusted_page>'


def _same_address(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{(parts.hostname or '').lower()}{parts.path}?{parts.query}"


def dedupe_results(results: Iterable[SearchResult]) -> tuple[SearchResult, ...]:
    """The first result for each address (its fragment and the host's case aside), at most the usual count."""
    kept: list[SearchResult] = []
    seen: set[str] = set()
    for result in results:
        key = _same_address(result.url)
        if key in seen:
            continue
        seen.add(key)
        kept.append(result)
        if len(kept) >= WEB_SEARCH_MAX_RESULTS:
            break
    return tuple(kept)


def _host_entry(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return f"{HOST_PREFIX}{host[len(_WWW):] if host.startswith(_WWW) else host}"


def result_scope(results: Iterable[SearchResult]) -> LinkScope:
    """Each result's address and its host, for the run's link scope."""
    return LinkScope.of(entry for result in results for entry in (result.url, _host_entry(result.url)))
