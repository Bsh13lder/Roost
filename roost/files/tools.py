"""``read_file_sent``: a file you sent, read as text and handed over as outside content.

The result is one escaped ``<untrusted_file>`` and the run is tainted by it (``FileRead.tainted``) exactly when its
text reached the model. Every refusal is a fixed plain sentence (``texts.py``) that names no word of the file."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.constants import BOT_FILES_PROMPT_MAX, CU_READ_FIND_MAX, MAIL_FILES_PROMPT_MAX
from roost.desk.card_redact import hide_card_numbers
from roost.files.numbering import file_at
from roost.files.store import ChatFileStore, FileDamaged, FileMeta
from roost.files.text import FileText, FileUnreadable, file_text
from roost.files.texts import (
    BAD_FILE_ARGS_TEXT, CUT_TEXT, FILE_DAMAGED_TEXT, MORE_TEXT, NO_SUCH_FILE_TEXT, IMAGE_KIND_TEXT, OTHER_KIND_TEXT, UNREADABLE_TEXT,
)


_UNREADABLE_KINDS = {"other": OTHER_KIND_TEXT, "image": IMAGE_KIND_TEXT}   # kept for you, never read as text


class ReadFileIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    file: int
    page: int = Field(default=1, ge=1)
    find: str | None = Field(default=None, min_length=1, max_length=CU_READ_FIND_MAX)


@dataclass(frozen=True)
class FileRead:
    text: str
    tainted: bool = False   # the file's text reached the model


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def quoted_name(name: str) -> str:
    """A sent file's name in a line the model reads: escaped and in quotes (a stranger's file can carry any name)."""
    return f'"{html.escape(name, quote=True)}"'


def wrap_file_text(name: str, found: FileText) -> str:
    """A file's text as one escaped ``<untrusted_file>``, with the page or cut hint after it."""
    body = f'<untrusted_file name="{_esc(name)}">{_esc(hide_card_numbers(found.text))}</untrusted_file>'
    if found.next_page and found.pages:
        return f"{body}\n{MORE_TEXT.format(page=found.page, pages=found.pages, next=found.next_page)}"
    return f"{body}\n{CUT_TEXT}" if found.more else body


def _parse(arguments: Mapping[str, Any]) -> ReadFileIn | None:
    try:
        return ReadFileIn.model_validate(dict(arguments))
    except ValidationError:
        return None


@dataclass(frozen=True)
class SentFiles:
    """What a run may read: the numbered list its prompt showed, taken once, so ``file=N`` never shifts mid-run."""

    store: ChatFileStore
    user_id: str
    files: tuple[FileMeta, ...]
    thread_id: str | None = None   # with it, a file fetched or a mail attachment kept during the run joins the end of the list

    async def listed(self) -> tuple[FileMeta, ...]:
        """The run's list, plus the files fetched and mail attachments kept in this chat since it was taken, after it: a number
        already shown never moves, and a file you send mid-run waits for the next run, as before."""
        if self.thread_id is None:
            return self.files
        known = {f.id for f in self.files}
        fetched = await self.store.bot_files(self.user_id, self.thread_id, BOT_FILES_PROMPT_MAX)
        kept = await self.store.mail_files(self.user_id, self.thread_id, MAIL_FILES_PROMPT_MAX)
        return self.files + tuple(f for f in (*fetched, *kept) if f.id not in known)

    async def read(self, arguments: Mapping[str, Any]) -> FileRead:
        return await read_file_sent(self.store, self.user_id, await self.listed(), arguments)


async def read_file_sent(store: ChatFileStore, user_id: str, files: tuple[FileMeta, ...],
                         arguments: Mapping[str, Any]) -> FileRead:
    """The file with this number in the run's list, read as the arguments say."""
    args = _parse(arguments)
    if args is None:
        return FileRead(BAD_FILE_ARGS_TEXT)
    meta = file_at(files, args.file)
    if meta is None:
        return FileRead(NO_SUCH_FILE_TEXT)
    try:
        stored = await store.get(user_id, meta.id)
    except FileDamaged:
        return FileRead(FILE_DAMAGED_TEXT)
    if stored is None:
        return FileRead(NO_SUCH_FILE_TEXT)
    if meta.kind in _UNREADABLE_KINDS:
        return FileRead(_UNREADABLE_KINDS[meta.kind])
    try:
        found = await file_text(stored.data, meta.kind, page=args.page, find=args.find)
    except FileUnreadable as exc:
        return FileRead(UNREADABLE_TEXT.get(exc.reason, UNREADABLE_TEXT["broken"]).format(name=quoted_name(meta.name)))
    return FileRead(wrap_file_text(meta.name, found), tainted=True)
