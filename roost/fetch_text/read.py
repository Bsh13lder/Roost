"""The fetch_text handler: fetch through the desk, tell the bytes' kind, extract in a thread, page and wrap.

Every refusal is a fixed sentence (``texts.py``) that names no word of the page; only a page whose text reached the
model comes back with ``FetchOutcome.page`` set, and that is when the runner taints the run and widens its link
scope, exactly as after ``open_page``."""

from __future__ import annotations

import asyncio
import html
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping
from urllib.parse import urlsplit

from roost.computer_use.read_text import find_lines, text_window
from roost.constants import COMPUTERS_BUSY_TEXT, FETCH_TEXT_MAX_BYTES, FETCH_TEXT_MIN_CHARS, FETCH_TEXT_TIMEOUT_S
from roost.desk import Desk, DeskBusy, DeskUnavailable, PageText
from roost.desk.card_redact import hide_card_numbers
from roost.desk.page_fetch import FetchFailed, FileTooBig
from roost.desk.url_policy import UrlBlocked
from roost.fetch_text.args import FetchTextArgs, parse_fetch_args
from roost.fetch_text.extract import ExtractFailed, extract_text, sniff
from roost.fetch_text.texts import (
    FETCH_BLOCKED_TEXT, FETCH_FAILED_TEXT, FETCH_MORE_TEXT, FETCH_NOT_HTML_TEXT, FETCH_PDF_TEXT, FETCH_TIMEOUT_TEXT,
    FETCH_TINY_TEXT, FETCH_TOO_BIG_TEXT, FETCH_UNAVAILABLE_TEXT,
)

Announce = Callable[[str], Awaitable[None]]
_PDF_SUFFIX = ".pdf"
_NO_LINES = "(no line holds those words)"
_NOTHING_MORE = "(nothing more to read)"


@dataclass(frozen=True)
class FetchOutcome:
    text: str                          # what the model reads
    page: PageText | None = None       # set only when page text reached the model: the run is tainted by it
    links: tuple[str, ...] = ()        # the page's links, for the run's link scope (with ``page``)


def looks_like_pdf_url(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(_PDF_SUFFIX)


def _host(url: str) -> str:
    return urlsplit(url).hostname or url


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _wrapped(page: PageText, head: str, body: str) -> str:
    """One escaped ``<untrusted_page>`` with the title in its header (compaction keeps title and address)."""
    title = f' title="{_esc(page.title)}"' if page.title else ""
    inner = _esc(hide_card_numbers(f"{head}\n{body}"))
    return f'<untrusted_page url="{_esc(page.url)}"{title}>{inner}</untrusted_page>'


def fetch_reply(page: PageText, *, start: int, find: str | None) -> str:
    """The page's text as one read: the lines with ``find``, or a window from ``start`` with how to read on."""
    what = f'Page text of "{page.title}"' if page.title else "Page text"
    if find:
        lines = find_lines(page.text, find)
        head = f'{what}: lines with "{find}" ({len(page.text)} characters searched).'
        return _wrapped(page, head, "\n".join(lines) if lines else _NO_LINES)
    chunk, end = text_window(page.text, start)
    head = f"{what}: characters {start}–{end} of {len(page.text)}."
    reply = _wrapped(page, head, chunk or _NOTHING_MORE)
    return f"{reply}\n{FETCH_MORE_TEXT.format(url=page.url, start=end)}" if end < len(page.text) else reply


async def _fetch(desk: Desk, url: str) -> bytes | str:
    """The bytes, or the sentence that says why there are none."""
    try:
        async with asyncio.timeout(FETCH_TEXT_TIMEOUT_S):
            return await desk.fetch_resource(url, FETCH_TEXT_MAX_BYTES)
    except UrlBlocked:
        return FETCH_BLOCKED_TEXT
    except DeskBusy:
        return COMPUTERS_BUSY_TEXT
    except DeskUnavailable:
        return FETCH_UNAVAILABLE_TEXT
    except FileTooBig:
        return FETCH_TOO_BIG_TEXT
    except FetchFailed as exc:
        return FETCH_FAILED_TEXT.format(why=exc)
    except TimeoutError:
        return FETCH_TIMEOUT_TEXT


async def run_fetch_text(desk: Desk, arguments: Mapping[str, Any], announce: Announce) -> FetchOutcome:
    """The tool call as the runner sees it: the arguments checked, the host announced, the page fetched."""
    args = parse_fetch_args(arguments)
    if isinstance(args, str):
        return FetchOutcome(args)
    await announce(f"reading {_host(args.url)}")
    return await fetch_page_text(desk, args)


async def fetch_page_text(desk: Desk, args: FetchTextArgs) -> FetchOutcome:
    """Fetch ``args.url`` through the bot's browser and hand its main text over, or say what to use instead."""
    if looks_like_pdf_url(args.url):
        return FetchOutcome(FETCH_PDF_TEXT)
    data = await _fetch(desk, args.url)
    if isinstance(data, str):
        return FetchOutcome(data)
    kind = sniff(data)
    if kind == "pdf":
        return FetchOutcome(FETCH_PDF_TEXT)
    if kind != "html":
        return FetchOutcome(FETCH_NOT_HTML_TEXT)
    try:
        async with asyncio.timeout(FETCH_TEXT_TIMEOUT_S):
            found = await asyncio.to_thread(extract_text, data)
    except TimeoutError:
        return FetchOutcome(FETCH_TIMEOUT_TEXT)
    except ExtractFailed:
        return FetchOutcome(FETCH_NOT_HTML_TEXT)
    if len(found.text) < FETCH_TEXT_MIN_CHARS:
        return FetchOutcome(FETCH_TINY_TEXT.format(host=_host(args.url)))
    page = PageText(url=args.url, title=found.title, text=found.text, truncated=False)
    return FetchOutcome(fetch_reply(page, start=args.start, find=args.find), page=page, links=found.links)
