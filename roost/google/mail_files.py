"""``mail_attachment``'s work: one attachment of one mail kept as a sent file (source ``mail``) in the run's chat.

Its size is checked from the mail's own list before anything is downloaded, again after, and its kind is read from
its bytes (``sniff_kind``), never from the name or Gmail's type. A picture or a kind Roost can't read is not kept."""

from __future__ import annotations

import re
from typing import Any

from roost.constants import CHAT_FILE_NAME_MAX_CHARS, MAIL_ATTACHMENT_MAX_BYTES
from roost.files.kinds import sniff_kind
from roost.files.store import ChatFileStore
from roost.files.tools import quoted_name
from roost.google import texts
from roost.google.accounts_pick import MailRef
from roost.google.gmail import Gmail, MailPart, parts_of
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome

_BAD_NAME_CHARS = re.compile(r"[/\\\x00-\x1f\x7f]")


def file_name(raw: str) -> str:
    """An attachment's name without path marks or control characters, cut like an upload's."""
    name = _BAD_NAME_CHARS.sub("", raw).strip()[:CHAT_FILE_NAME_MAX_CHARS].strip()
    return name or "attachment"


async def _number(ctx: RecordContext, file_id: str) -> str:
    listed = await ctx.files.listed() if ctx.files is not None else ()
    number = next((n for n, f in enumerate(listed, 1) if f.id == file_id), None)
    return texts.SAVED_NUMBER.format(number=number) if number is not None else ""


async def _part(gmail: Gmail, token: str, ref: MailRef, number: int) -> MailPart | str:
    message = await gmail.message(token, ref.gmail_id, light=True)
    payload: Any = message.get("payload") or {}
    part = next((p for p in parts_of(payload) if p.number == number), None) if isinstance(payload, dict) else None
    if part is None:
        return texts.NO_SUCH_PART.format(part=number)
    if part.size > MAIL_ATTACHMENT_MAX_BYTES:
        return texts.TOO_BIG
    return part


async def keep_attachment(gmail: Gmail, files: ChatFileStore, token: str, ref: MailRef, number: int,
                          ctx: RecordContext) -> ToolOutcome:
    """Download part ``number`` of the mail and keep it in this chat; one plain sentence for every refusal."""
    if ctx.thread_id is None:
        return ToolOutcome(texts.NO_CHAT)
    part = await _part(gmail, token, ref, number)
    if isinstance(part, str):
        return ToolOutcome(part)
    data = await gmail.attachment(token, ref.gmail_id, part.attachment_id)
    if len(data) > MAIL_ATTACHMENT_MAX_BYTES:
        return ToolOutcome(texts.TOO_BIG)
    name = file_name(part.name)
    kind = sniff_kind(name, data)
    if kind is None or kind == "image":
        return ToolOutcome(texts.CANT_READ_KIND)
    stored = await files.add(ctx.user_id, ctx.thread_id, name, kind, data, source="mail")
    text = texts.SAVED.format(name=quoted_name(name)) + await _number(ctx, stored.meta.id)
    return ToolOutcome(text, tainted=True)   # the name, like the file, came from outside
