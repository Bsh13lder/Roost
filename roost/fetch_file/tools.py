"""``FileFetchTools``: fetch_file, a bot downloads one file you asked for and sends it to you in the chat.

It never runs from ``run``: the gate always asks (or the owner-chat reviewer judges it in your own chat), ``prepare``
builds the card (Site · Link · Name) from the checked link, and only ``execute``, on exactly that stored step, reaches
the bot's browser. The file joins the run's own chat as the bot's message ("Here's the file from <host>."), marked
from outside; the result the model reads is fixed words that never name the file."""

from __future__ import annotations

import asyncio
from typing import Any, Callable
from urllib.parse import unquote, urlsplit

from roost.approvals.models import ArgRow, PendingCall
from roost.connectors.limits import RunCounter
from roost.constants import (
    APPROVAL_TITLE_MAX_CHARS, COMPUTERS_BUSY_TEXT, FETCH_FILE_MAX_BYTES, FETCH_FILE_RUNS_TRACKED,
    FETCH_FILE_SNIFF_BYTES, FETCH_FILE_TIMEOUT_S, FETCH_FILES_PER_RUN_MAX,
)
from roost.desk import Desk, DeskBusy, DeskUnavailable
from roost.desk.page_fetch import FetchFailed, FileTooBig
from roost.desk.url_policy import UrlBlocked
from roost.fetch_file import texts
from roost.fetch_file.models import StoredFetch, parse_args, parse_stored
from roost.fetch_file.tool_spec import FETCH_FILE
from roost.files.kinds import sniff_kind
from roost.files.names import FALLBACK_NAME, clean_name
from roost.files.numbering import numbered_files
from roost.files.prompt import kind_label, size_text
from roost.talk.domain_tools import RecordContext
from roost.talk.new_site import askable_url, url_host
from roost.talk.outcome import ToolOutcome
from roost.talk.store import message_out

DeskFor = Callable[[str, Any], Desk]
_FLOOR = "download"
_TOPIC = "files"
_HTML_MARKS = (b"<!doctype html", b"<html")


def file_name_for(given: str | None, url: str) -> str:
    """The name the file gets: the given one cleaned, else the link's last path part, else ``file``."""
    if given and clean_name(given) != FALLBACK_NAME:
        return clean_name(given)
    last = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    return clean_name(last)


def looks_like_html(data: bytes) -> bool:
    """A web page, not a file: an HTML start in the first bytes, case aside."""
    head = data[:FETCH_FILE_SNIFF_BYTES].lower()
    return any(mark in head for mark in _HTML_MARKS)


def _rows(stored: StoredFetch) -> tuple[ArgRow, ...]:
    return (ArgRow("site", "Site", stored.site), ArgRow("url", "Link", stored.url), ArgRow("name", "Name", stored.name))


def _checked(stored: StoredFetch) -> str | None:
    """The stored link, checked again exactly as ``prepare`` checked it; ``None`` when it no longer passes."""
    url = askable_url(stored.url)
    return url if url == stored.url and url_host(url) == stored.site else None


async def _download(desk: Desk, url: str) -> bytes | str:
    """The file's bytes, or the sentence that says why there are none."""
    try:
        async with asyncio.timeout(FETCH_FILE_TIMEOUT_S):
            return await desk.fetch_resource(url, FETCH_FILE_MAX_BYTES)
    except UrlBlocked:
        return texts.BAD_LINK_TEXT
    except DeskBusy:
        return COMPUTERS_BUSY_TEXT
    except DeskUnavailable:
        return texts.UNAVAILABLE_TEXT
    except FileTooBig:
        return texts.TOO_BIG_TEXT
    except FetchFailed:
        return texts.FETCH_FAILED_TEXT
    except TimeoutError:
        return texts.TIMEOUT_TEXT


def _failed(text: str) -> ToolOutcome:
    return ToolOutcome(text, failed=True)


class FileFetchTools:
    names: frozenset[str] = frozenset({FETCH_FILE})

    def __init__(self, bots: Any, desks: DeskFor, talk: Any, files: Any, events: Any,
                 counter: RunCounter | None = None) -> None:
        self._bots, self._desks, self._talk, self._files, self._events = bots, desks, talk, files, events
        self._counter = counter or RunCounter(limit=FETCH_FILES_PER_RUN_MAX, tracked=FETCH_FILE_RUNS_TRACKED)

    def activity(self, name: str) -> str:
        return texts.ACTIVITY

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        return _failed(texts.ASK_ONLY_TEXT)   # only a card's (or the reviewer's) stored step downloads

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | str:
        args = parse_args(arguments)
        if args is None:
            return texts.BAD_ARGS_TEXT
        url = askable_url(args.url)
        if url is None:
            return texts.BAD_LINK_TEXT
        if self._counter.spent(ctx.run_id):
            return texts.RUN_CAP_TEXT
        host = url_host(url)
        stored = StoredFetch(url=url, name=file_name_for(args.name, url), site=host)
        return PendingCall(tool=FETCH_FILE, arguments=stored.model_dump(), topic=_TOPIC,
                           title=texts.TITLE.format(host=host)[:APPROVAL_TITLE_MAX_CHARS], floor=_FLOOR,
                           rows=_rows(stored), tainted_basis=ctx.tainted)

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """The stored step, after your Allow or the reviewer's ``fits``: the link is checked again, then fetched."""
        stored = parse_stored(resolved)
        if stored is None:
            return _failed(texts.BAD_ARGS_TEXT)
        url = _checked(stored)
        if url is None:
            return _failed(texts.BAD_LINK_TEXT)
        if ctx.thread_id is None:
            return _failed(texts.NO_CHAT_TEXT)
        bot = await self._bots.get(ctx.user_id, ctx.bot_id)
        if bot is None:
            return _failed(texts.UNAVAILABLE_TEXT)
        if not self._counter.take(ctx.run_id):
            return _failed(texts.RUN_CAP_TEXT)
        data = await _download(self._desks(bot.id, bot.computer), url)
        if isinstance(data, str):
            return _failed(data)
        if looks_like_html(data):
            return _failed(texts.HTML_PAGE_TEXT)
        return await self._send(stored, data, ctx, ctx.thread_id)

    async def _send(self, stored: StoredFetch, data: bytes, ctx: RecordContext, thread_id: str) -> ToolOutcome:
        """The bot's message with the file on it, in the run's own chat, marked from outside."""
        name = clean_name(stored.name)
        kind = sniff_kind(name, data, allow_other=True) or "other"
        message = await self._talk.add_message(ctx.user_id, thread_id, "bot", texts.CAPTION.format(host=stored.site),
                                               tainted=True, author_bot_id=ctx.bot_id)
        kept = await self._files.add_bot_file(ctx.user_id, thread_id, message.id, name, kind, data)
        await self._events.publish(ctx.user_id, {"type": "message", "thread_id": thread_id,
                                                 "message": message_out(message, (), (kept.meta.to_json(),))})
        label = kind_label(kind)
        shown = {"kind": label[:1].upper() + label[1:], "size": size_text(len(data))}
        number = await self._number(ctx, thread_id, kept.meta.id)
        if number is None:
            return ToolOutcome(texts.SENT_IN_CHAT_TEXT.format(**shown))
        return ToolOutcome(texts.SENT_TEXT.format(n=number, **shown))

    async def _number(self, ctx: RecordContext, thread_id: str, file_id: str) -> int | None:
        """The file's number in the list ``read_file_sent`` reads (the run's own, else the chat's), or None."""
        listed = (await ctx.files.listed() if ctx.files is not None
                  else await numbered_files(self._files, ctx.user_id, thread_id))
        ids = [meta.id for meta in listed]
        return ids.index(file_id) + 1 if file_id in ids else None
