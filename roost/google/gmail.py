"""Gmail's REST calls (list, get, labels, attachments.get) on the fixed host, and the reader that turns one
message into its headers, its text and its attachment list.

Every path is built here from a Gmail id checked against ``GMAIL_ID_RE``; a 404 (or a 400 for an id Gmail does not
know) is ``NoSuchMail``, any other failure one plain sentence. Only the status and Google's short error code are
logged, never a body."""

from __future__ import annotations

import base64
import binascii
import codecs
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterator, Mapping

from roost.constants import (
    GMAIL_ATTACHMENT_ID_RE, GMAIL_HOST, GMAIL_ID_RE, GMAIL_LABELS_PATH, GMAIL_MESSAGES_PATH, MAIL_ATTACHMENT_RESPONSE_MAX_BYTES,
    MAIL_TEXT_MAX_CHARS,
)
from roost.google import texts
from roost.google.http import GoogleHttp, answer_json, error_code
from roost.google.mail_html import html_words
from roost.google.models import GoogleRefused

logger = logging.getLogger(__name__)
_GMAIL_ID = re.compile(GMAIL_ID_RE)
_ATTACHMENT_ID = re.compile(GMAIL_ATTACHMENT_ID_RE)
_CHARSET = re.compile(r"charset\s*=\s*\"?([A-Za-z0-9._-]+)", re.IGNORECASE)
_PART_FIELDS = "partId,filename,mimeType,headers,body/size,body/attachmentId"
# A light read (search rows, finding an attachment): headers and the parts' names and sizes, never a body.
LIGHT_FIELDS = (f"id,threadId,labelIds,internalDate,payload({_PART_FIELDS},parts({_PART_FIELDS},"
                f"parts({_PART_FIELDS},parts({_PART_FIELDS}))))")


class NoSuchMail(LookupError):
    """Gmail knows no such message (or attachment) in this account."""


@dataclass(frozen=True)
class MailPart:
    number: int
    name: str
    size: int
    attachment_id: str
    mime: str


@dataclass(frozen=True)
class MailHead:
    gmail_id: str
    when: datetime | None
    sender: str
    to: str
    date: str
    subject: str
    labels: tuple[str, ...]
    parts: tuple[MailPart, ...]

    @property
    def unread(self) -> bool:
        return "UNREAD" in self.labels


def _walk(payload: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    yield payload
    for part in payload.get("parts") or ():
        if isinstance(part, Mapping):
            yield from _walk(part)


def header(payload: Mapping[str, Any], name: str) -> str:
    wanted = name.lower()
    for item in payload.get("headers") or ():
        if isinstance(item, Mapping) and str(item.get("name", "")).lower() == wanted:
            return str(item.get("value", ""))
    return ""


def parts_of(payload: Mapping[str, Any]) -> tuple[MailPart, ...]:
    """The attachments, numbered from 1 in the message's own order (a part with a name and an attachment id)."""
    found: list[MailPart] = []
    for part in _walk(payload):
        body = part.get("body") if isinstance(part.get("body"), Mapping) else {}
        name, attachment = str(part.get("filename") or ""), str(body.get("attachmentId") or "")
        if name and attachment:
            size = body.get("size") if isinstance(body.get("size"), int) else 0
            found.append(MailPart(len(found) + 1, name, size, attachment, str(part.get("mimeType") or "")))
    return tuple(found)


def head_of(message: Mapping[str, Any]) -> MailHead:
    payload = message.get("payload") if isinstance(message.get("payload"), Mapping) else {}
    try:
        when = datetime.fromtimestamp(int(message.get("internalDate", "")) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        when = None
    labels = tuple(str(x) for x in message.get("labelIds") or () if isinstance(x, str))
    return MailHead(str(message.get("id", "")), when, header(payload, "From"), header(payload, "To"),
                    header(payload, "Date"), header(payload, "Subject"), labels, parts_of(payload))


def _decoded(part: Mapping[str, Any]) -> str | None:
    body = part.get("body") if isinstance(part.get("body"), Mapping) else {}
    data = body.get("data")
    if not isinstance(data, str) or not data:
        return None
    try:
        raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        return None
    found = _CHARSET.search(header(part, "Content-Type"))
    charset = found.group(1) if found else "utf-8"
    try:
        codecs.lookup(charset)
    except LookupError:
        charset = "utf-8"
    return raw.decode(charset, errors="replace")


def _body_of(payload: Mapping[str, Any], mime: str) -> str | None:
    for part in _walk(payload):
        if str(part.get("mimeType", "")).lower() == mime and not part.get("filename"):
            text = _decoded(part)
            if text is not None:
                return text
    return None


def mail_text_of(payload: Mapping[str, Any]) -> tuple[str, bool]:
    """The mail's text (``text/plain``, else ``text/html`` reduced to words), cut at ``MAIL_TEXT_MAX_CHARS``;
    the bool says it was cut."""
    plain = _body_of(payload, "text/plain")
    text = plain if plain is not None else html_words(_body_of(payload, "text/html") or "")
    text = text.replace("\r\n", "\n").strip()
    return (text[:MAIL_TEXT_MAX_CHARS], True) if len(text) > MAIL_TEXT_MAX_CHARS else (text, False)


def _checked(value: str, pattern: re.Pattern[str] = _GMAIL_ID) -> str:
    if not pattern.fullmatch(value):
        raise NoSuchMail(value)
    return value


class Gmail:
    def __init__(self, http: GoogleHttp) -> None:
        self._http = http

    async def _get(self, token: str, path: str, params: Mapping[str, Any] | None = None,
                   max_bytes: int | None = None) -> dict[str, Any]:
        response = await self._http.request("GET", GMAIL_HOST, path, token=token, params=params, max_bytes=max_bytes)
        if response.status_code in (400, 404):
            raise NoSuchMail(path)
        if response.status_code != 200:
            logger.warning("Gmail refused a read: status %s, %s", response.status_code, error_code(response))
            raise GoogleRefused(texts.GMAIL_UNREACHABLE)
        return answer_json(response)

    async def search_ids(self, token: str, query: str, limit: int) -> tuple[str, ...]:
        params = {"maxResults": limit, **({"q": query} if query else {})}
        found = (await self._get(token, GMAIL_MESSAGES_PATH, params)).get("messages") or ()
        ids = (str(m.get("id", "")) for m in found if isinstance(m, Mapping))
        return tuple(i for i in ids if _GMAIL_ID.fullmatch(i))[:limit]

    async def message(self, token: str, gmail_id: str, *, light: bool = False) -> dict[str, Any]:
        params = {"format": "full", **({"fields": LIGHT_FIELDS} if light else {})}
        return await self._get(token, f"{GMAIL_MESSAGES_PATH}/{_checked(gmail_id)}", params)

    async def labels(self, token: str) -> dict[str, str]:
        """Label ids to names; ``{}`` when Gmail won't list them (the rows then show the ids)."""
        try:
            found = (await self._get(token, GMAIL_LABELS_PATH)).get("labels") or ()
        except (GoogleRefused, NoSuchMail):
            return {}
        return {str(x.get("id")): str(x.get("name")) for x in found if isinstance(x, Mapping) and x.get("id")}

    async def attachment(self, token: str, gmail_id: str, attachment_id: str) -> bytes:
        path = f"{GMAIL_MESSAGES_PATH}/{_checked(gmail_id)}/attachments/{_checked(attachment_id, _ATTACHMENT_ID)}"
        data = (await self._get(token, path, max_bytes=MAIL_ATTACHMENT_RESPONSE_MAX_BYTES)).get("data")
        if not isinstance(data, str):
            raise NoSuchMail(path)
        try:
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
        except (binascii.Error, ValueError):
            raise GoogleRefused(texts.GMAIL_UNREACHABLE) from None
