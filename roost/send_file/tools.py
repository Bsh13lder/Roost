"""``FileSendTools``: send_file, a bot's own file into the run's chat.

The file comes from the bot's workspace (``workspace_file.py``, under the same per-bot lock as its programs) or is a
PDF on the Board. It joins the chat as the bot's message ("Here's the file."), marked when outside content may
be in it: the run read some, the workspace holds some, or the document wears the mark. It is kept like a fetched file
(source ``bot``, with its ``origin``), so read_file_sent, mac_save_file, drive_save and upload_file take it by its number; what
leaves the chat still meets those tools' own checks."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from roost.connectors.limits import RunCounter
from roost.constants import SEND_FILE_MAX_BYTES, SEND_FILE_RUNS_TRACKED, SEND_FILES_PER_RUN_MAX
from roost.desk import Desk, DeskUnavailable
from roost.documents.render import pdf_bytes_of
from roost.documents.tools import match_document
from roost.files.kinds import sniff_kind
from roost.files.names import FALLBACK_NAME, clean_name
from roost.files.numbering import numbered_files
from roost.files.origin import BOARD, MADE, OUTSIDE
from roost.files.prompt import kind_label, size_text
from roost.programs.args import workspace_path
from roost.send_file import texts
from roost.send_file.tool_spec import SEND_FILE
from roost.send_file.workspace_file import read_workspace_file
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome
from roost.talk.store import message_out

_PDF_ENDING = ".pdf"


class SendFileArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    path: str | None = None
    document: str | None = None
    name: str | None = None

    @field_validator("path")
    @classmethod
    def _path(cls, value: str | None) -> str | None:
        return workspace_path(value) if value else None

    @model_validator(mode="after")
    def _one_source(self) -> "SendFileArgs":
        if bool(self.path) == bool((self.document or "").strip()):
            raise ValueError("one of path and document")
        return self


@dataclass(frozen=True)
class _Found:
    name: str
    data: bytes
    tainted: bool
    origin: str


def _failed(text: str, *, tainted: bool = False) -> ToolOutcome:
    return ToolOutcome(text, failed=True, tainted=tainted)


def _shown_name(given: str | None, own: str) -> str:
    return clean_name(given) if given and clean_name(given) != FALLBACK_NAME else clean_name(own)


class FileSendTools:
    names: frozenset[str] = frozenset({SEND_FILE})

    def __init__(self, desks: Callable[[str], Desk], marks: Any, internet: Callable[[str, str], Awaitable[bool]],
                 limits: Any, documents: Any, talk: Any, files: Any, events: Any) -> None:
        self._desks, self._marks, self._internet, self._limits = desks, marks, internet, limits
        self._documents, self._talk, self._files, self._events = documents, talk, files, events
        self._counter = RunCounter(limit=SEND_FILES_PER_RUN_MAX, tracked=SEND_FILE_RUNS_TRACKED)

    def activity(self, name: str) -> str:
        return texts.ACTIVITY

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            args = SendFileArgs.model_validate(arguments)
        except ValidationError:
            return _failed(texts.BAD_ARGS_TEXT)
        if ctx.thread_id is None:
            return _failed(texts.NO_CHAT_TEXT)
        if self._counter.spent(ctx.run_id):
            return _failed(texts.RUN_CAP_TEXT)
        found = await (self._from_workspace(args, ctx) if args.path else self._from_board(args, ctx))
        if isinstance(found, ToolOutcome):
            return found
        self._counter.take(ctx.run_id)
        return await self._post(found, ctx, ctx.thread_id)

    async def _from_workspace(self, args: SendFileArgs, ctx: RecordContext) -> _Found | ToolOutcome:
        path = args.path or ""
        try:
            async with self._limits.lock(ctx.bot_id):       # one workspace call at a time, as the program tools
                data = await read_workspace_file(self._desks(ctx.bot_id), path)
        except DeskUnavailable:
            return _failed(texts.UNAVAILABLE_TEXT)
        if isinstance(data, str):
            return _failed(data)
        tainted = (ctx.tainted or await self._internet(ctx.user_id, ctx.bot_id)
                   or await self._marks.marked(ctx.user_id, ctx.bot_id))
        return _Found(_shown_name(args.name, path.rsplit("/", 1)[-1]), data, tainted, OUTSIDE if tainted else MADE)

    async def _from_board(self, args: SendFileArgs, ctx: RecordContext) -> _Found | ToolOutcome:
        match = match_document(await self._documents.list(ctx.user_id), args.document or "", change=True)
        if isinstance(match, ToolOutcome):
            return match
        if match.kind != "pdf":
            return _failed(texts.NOT_PDF_TEXT, tainted=match.tainted)
        document = await self._documents.get(ctx.user_id, match.id)
        if document is None:
            return _failed(texts.UNREADABLE_TEXT, tainted=match.tainted)
        try:
            data = await asyncio.to_thread(pdf_bytes_of, document)
        except ValueError:                                   # a damaged blob
            return _failed(texts.UNREADABLE_TEXT, tainted=match.tainted)
        if len(data) > SEND_FILE_MAX_BYTES:
            return _failed(texts.TOO_BIG_TEXT, tainted=match.tainted)
        title = match.title if match.title.lower().endswith(_PDF_ENDING) else f"{match.title}{_PDF_ENDING}"
        tainted = ctx.tainted or match.tainted
        if match.created_by_bot is None:                     # yours: its real title, whatever name the bot gives it
            return _Found(clean_name(title), data, tainted, BOARD)
        return _Found(_shown_name(args.name, title), data, tainted, OUTSIDE if tainted else MADE)

    async def _post(self, found: _Found, ctx: RecordContext, thread_id: str) -> ToolOutcome:
        """The bot's message with the file on it, in the run's own chat."""
        kind = sniff_kind(found.name, found.data, allow_other=True) or "other"
        message = await self._talk.add_message(ctx.user_id, thread_id, "bot", texts.CAPTION, tainted=found.tainted,
                                               author_bot_id=ctx.bot_id)
        kept = await self._files.add_bot_file(ctx.user_id, thread_id, message.id, found.name, kind, found.data,
                                              origin=found.origin)
        await self._events.publish(ctx.user_id, {"type": "message", "thread_id": thread_id,
                                                 "message": message_out(message, (), (kept.meta.to_json(),))})
        label = kind_label(kind)
        shown = {"kind": label[:1].upper() + label[1:], "size": size_text(len(found.data))}
        number = await self._number(ctx, thread_id, kept.meta.id)
        text = (texts.SENT_IN_CHAT_TEXT.format(**shown) if number is None
                else texts.SENT_TEXT.format(n=number, **shown))
        return ToolOutcome(text, tainted=found.tainted)

    async def _number(self, ctx: RecordContext, thread_id: str, file_id: str) -> int | None:
        """The file's number in the run's own list (else the chat's), or None when it isn't listed."""
        listed = (await ctx.files.listed() if ctx.files is not None
                  else await numbered_files(self._files, ctx.user_id, thread_id))
        ids = [meta.id for meta in listed]
        return ids.index(file_id) + 1 if file_id in ids else None
