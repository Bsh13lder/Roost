"""Writing a mail (Google mail and Drive, task 5): the addresses checked, the message built, a reply threaded, and the
two Gmail calls that take it (``users.messages.send`` and ``users.drafts.create``) on the fixed host.

The message is built once with the stdlib's ``EmailMessage`` (default policy), plain text only, and kept as its exact
base64url bytes: a card stores those bytes and its Yes sends them, never a message built again from a model's words.
No header ever carries a CR or LF: an address, a subject or a reply's Message-ID with one is refused before any build,
and the policy refuses one again. A reply's ``In-Reply-To`` and ``References`` come only from the original's own
Message-ID values that look like one, so a mail can never smuggle a header in."""

from __future__ import annotations

import base64
import logging
import re
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import getaddresses, parseaddr
from typing import Any, Mapping

from roost.constants import (
    GMAIL_DRAFTS_PATH, GMAIL_HOST, GMAIL_ID_RE, GMAIL_SEND_PATH, MAIL_ADDRESS_MAX_CHARS, MAIL_MESSAGE_ID_RE,
    MAIL_RECIPIENTS_MAX, MAIL_REFERENCES_KEPT_MAX, MAIL_REPLY_PREFIX, MAIL_SEND_SUBJECT_MAX,
)
from roost.computer_use.contact import MAIL_PREFIX, contact_details
from roost.google import texts
from roost.google.gmail import header
from roost.google.http import GoogleHttp, answer_json, error_code
from roost.google.models import GoogleRefused

logger = logging.getLogger(__name__)
_MESSAGE_ID = re.compile(MAIL_MESSAGE_ID_RE)
_GMAIL_ID = re.compile(GMAIL_ID_RE)
_LINE_BREAKS = frozenset("\r\n\x00  \x85")
_REPLY = re.compile(r"^re\s*:", re.IGNORECASE)
_SHOWN_BAD_CHARS = 80


class MailRefused(GoogleRefused):
    """A plain sentence for the bot: nothing was built or sent."""


def _one_line(value: str) -> bool:
    return not any(ch in _LINE_BREAKS for ch in value)


def _shown(value: str) -> str:
    """A refused address as the sentence quotes it: one line, cut."""
    flat = " ".join(value.replace("\r", " ").replace("\n", " ").split())
    return flat[:_SHOWN_BAD_CHARS]


def checked_address(value: str) -> str:
    """The bare address ``value`` names (``Ana <ana@example.com>`` or ``ana@example.com``), or ``MailRefused``."""
    name, address = parseaddr(value)
    local, at, domain = address.rpartition("@")
    plain = (bool(address) and _one_line(value) and "," not in value and ";" not in value
             and len(address) <= MAIL_ADDRESS_MAX_CHARS and address.count("@") == 1 and at
             and local and "." in domain.strip(".") and not any(ch.isspace() for ch in address))
    if not plain:
        raise MailRefused(texts.BAD_ADDRESS.format(value=_shown(value)))
    return address


def checked_recipients(to: list[str], cc: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if not to:
        raise MailRefused(texts.NO_RECIPIENT)
    if len(to) + len(cc) > MAIL_RECIPIENTS_MAX:
        raise MailRefused(texts.TOO_MANY_RECIPIENTS.format(max=MAIL_RECIPIENTS_MAX))
    return tuple(checked_address(v) for v in to), tuple(checked_address(v) for v in cc)


def checked_subject(subject: str) -> str:
    if not _one_line(subject):
        raise MailRefused(texts.SUBJECT_ONE_LINE)
    if len(subject) > MAIL_SEND_SUBJECT_MAX:
        raise MailRefused(texts.SUBJECT_TOO_LONG.format(max=MAIL_SEND_SUBJECT_MAX))
    return subject.strip()


@dataclass(frozen=True)
class ReplyHead:
    """What a reply carries from the mail it answers: its Gmail thread, its Message-ID chain, and the addresses it
    came from (its own From and Reply-To, read from the mail Roost fetched, never from a model's words)."""
    thread_id: str | None
    in_reply_to: str
    references: tuple[str, ...]
    subject: str
    answers: frozenset[str] = frozenset()


def reply_head(message: Mapping[str, Any]) -> ReplyHead | None:
    """The threading of ``message`` (Gmail's own shape), or ``None`` when it has no Message-ID to answer."""
    found = message.get("payload")
    payload: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
    own = header(payload, "Message-ID").strip()
    if not _MESSAGE_ID.fullmatch(own):
        return None
    older = [ref for ref in header(payload, "References").split() if _MESSAGE_ID.fullmatch(ref) and ref != own]
    kept = (*older[-(MAIL_REFERENCES_KEPT_MAX - 1):], own)
    thread = str(message.get("threadId") or "")
    subject = header(payload, "Subject")
    return ReplyHead(thread if _GMAIL_ID.fullmatch(thread) else None, own, kept,
                     subject if _one_line(subject) else "", answered_addresses(payload))


def answered_addresses(payload: Mapping[str, Any]) -> frozenset[str]:
    """The answered mail's own From and Reply-To addresses: the address part alone (``getaddresses``), so a display
    name that looks like another address (``"ana@good.com" <evil@x.com>``) counts only as ``evil@x.com``."""
    pairs = getaddresses([header(payload, "From"), header(payload, "Reply-To")])
    return frozenset(as_contact(address) for _, address in pairs if address.count("@") == 1)


def your_addresses(messages: tuple[str, ...]) -> frozenset[str]:
    """The email addresses in your own messages, in the contact rule's normal form."""
    return frozenset(d for text in messages for d in contact_details(text) if d.startswith(MAIL_PREFIX))


def as_contact(address: str) -> str:
    """An address in the contact rule's normal form (``mail:`` and lower case), to compare with the ones you gave."""
    return f"{MAIL_PREFIX}{address.casefold()}"


def reply_subject(subject: str, head: ReplyHead) -> str:
    """"Re: " added once; an empty subject answers with the original's."""
    base = subject or head.subject[:MAIL_SEND_SUBJECT_MAX - len(MAIL_REPLY_PREFIX)]
    return base if _REPLY.match(base) else MAIL_REPLY_PREFIX + base


def build_mime(sender: str, to: tuple[str, ...], cc: tuple[str, ...], subject: str, text: str,
               reply: ReplyHead | None) -> bytes:
    """The message's exact bytes; ``MailRefused`` for a header that would hold a line break."""
    if not all(_one_line(v) for v in (sender, subject, *to, *cc)):
        raise MailRefused(texts.SUBJECT_ONE_LINE)
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject
    if reply is not None:
        message["In-Reply-To"] = reply.in_reply_to
        message["References"] = " ".join(reply.references)
    message.set_content(text)
    try:
        return message.as_bytes(policy=SMTP)
    except ValueError:
        raise MailRefused(texts.SUBJECT_ONE_LINE) from None


def encode_raw(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


class GmailOutbox:
    """``users.messages.send`` and ``users.drafts.create`` on the fixed host; only the status and Google's short
    error code are ever logged."""

    def __init__(self, http: GoogleHttp) -> None:
        self._http = http

    async def _post(self, token: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
        response = await self._http.request("POST", GMAIL_HOST, path, token=token, json=body)
        if response.status_code == 400:
            logger.info("Gmail refused a mail: %s", error_code(response))
            raise MailRefused(texts.MAIL_NOT_TAKEN)
        if response.status_code != 200:
            logger.warning("Gmail refused a mail: status %s, %s", response.status_code, error_code(response))
            raise GoogleRefused(texts.GMAIL_UNREACHABLE)
        return answer_json(response)

    @staticmethod
    def _message(raw: str, thread_id: str | None) -> dict[str, Any]:
        return {"raw": raw, **({"threadId": thread_id} if thread_id else {})}

    async def send(self, token: str, raw: str, thread_id: str | None) -> None:
        await self._post(token, GMAIL_SEND_PATH, self._message(raw, thread_id))

    async def draft(self, token: str, raw: str, thread_id: str | None) -> None:
        await self._post(token, GMAIL_DRAFTS_PATH, {"message": self._message(raw, thread_id)})
