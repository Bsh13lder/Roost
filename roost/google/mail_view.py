"""How mail reaches the model: a search row per mail and one escaped ``<untrusted_mail>`` for a read. Every
word that came with a mail (sender, subject, text, attachment names) is escaped; nothing in it is ever markup."""

from __future__ import annotations

import html
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Any, Mapping

from roost.constants import MAIL_SENDER_SHOWN_MAX, MAIL_SUBJECT_SHOWN_MAX, MAIL_TEXT_MAX_CHARS
from roost.desk.card_redact import hide_card_numbers
from roost.files.prompt import size_text
from roost.files.tools import quoted_name
from roost.google import texts
from roost.google.accounts_pick import mail_id, shown_name
from roost.google.gmail import MailHead, head_of, mail_text_of
from roost.google.models import GoogleAccount
from roost.timezones import local_tz

_HIDDEN_LABELS = frozenset({"UNREAD"})


@dataclass(frozen=True)
class FoundMail:
    account: GoogleAccount
    head: MailHead
    labels: Mapping[str, str]   # the account's label ids to names


def _esc(text: str, limit: int | None = None) -> str:
    words = " ".join(text.split())
    if limit is not None and len(words) > limit:
        words = words[: limit - 1].rstrip() + "…"
    return html.escape(words, quote=True)


def _sender(raw: str) -> str:
    name, address = parseaddr(raw)
    return _esc(name or address or raw, MAIL_SENDER_SHOWN_MAX) or "(no sender)"


def _when(head: MailHead) -> str:
    return head.when.astimezone(local_tz()).strftime("%Y-%m-%d %H:%M") if head.when is not None else "(no date)"


def search_row(found: FoundMail) -> str:
    head = found.head
    bits = [f"[{shown_name(found.account)}] {mail_id(found.account, head.gmail_id)}", _when(head),
            f"From {_sender(head.sender)}", _esc(head.subject, MAIL_SUBJECT_SHOWN_MAX) or "(no subject)"]
    if head.unread:
        bits.append("unread")
    if head.parts:
        bits.append(f"📎{len(head.parts)}")
    labels = [found.labels.get(label, label) for label in head.labels if label not in _HIDDEN_LABELS]
    if labels:
        bits.append(_esc(", ".join(labels), MAIL_SUBJECT_SHOWN_MAX))
    return " · ".join(bits)


def search_text(found: list[FoundMail], notes: list[str]) -> str:
    """The rows (newest first) after the lead, then any account's own note (a sign-in to renew)."""
    lines = [texts.ROWS_LEAD, *(search_row(f) for f in found)] if found else [texts.NO_MAIL_FOUND]
    return "\n".join([*lines, *notes])


def read_text(account: GoogleAccount, message: Mapping[str, Any]) -> str:
    """One mail as escaped outside content, with the cut line and its attachment list after it."""
    head = head_of(message)
    payload = message.get("payload") if isinstance(message.get("payload"), Mapping) else {}
    body, cut = mail_text_of(payload)
    attrs = (f'account="{shown_name(account)}" from="{html.escape(head.sender, quote=True)}" '
             f'to="{html.escape(head.to, quote=True)}" date="{html.escape(head.date, quote=True)}" '
             f'subject="{html.escape(head.subject, quote=True)}"')
    shown = html.escape(hide_card_numbers(body), quote=True) or texts.NO_TEXT
    lines = [texts.MAIL_NOTE, f"<untrusted_mail {attrs}>{shown}</untrusted_mail>"]
    if cut:
        lines.append(texts.MAIL_CUT.format(chars=f"{MAIL_TEXT_MAX_CHARS:,}"))
    if head.parts:
        lines.append(texts.PARTS_LEAD)
        lines.extend(f"part {p.number}: {quoted_name(p.name)} ({size_text(p.size)})" for p in head.parts)
    return "\n".join(lines)
