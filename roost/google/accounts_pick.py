"""Which of the bot's Google accounts a call means, and the mail id that names one account's mail.

A mail id is shown and taken as ``<account short>:<gmail id>``: the short is the start of Roost's own account id,
looked up only among the accounts this bot may use, so no id reaches another account's (or another user's) mail."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from roost.constants import (
    DRIVE_ID_RE, GMAIL_ID_RE, GOOGLE_SCOPE_DRIVE_FILE, GOOGLE_SCOPE_GMAIL_MODIFY, MAIL_ID_SHORT_CHARS,
)
from roost.google import texts
from roost.google.models import GoogleAccount

_GMAIL_ID = re.compile(GMAIL_ID_RE)
_DRIVE_ID = re.compile(DRIVE_ID_RE)


def shown_name(account: GoogleAccount) -> str:
    """The account's name as the bot reads it (the owner's words, escaped like any shown text)."""
    return html.escape(account.name, quote=True)


def short_of(account: GoogleAccount) -> str:
    return account.id.replace("-", "").lower()[:MAIL_ID_SHORT_CHARS]


def mail_id(account: GoogleAccount, gmail_id: str) -> str:
    return f"{short_of(account)}:{gmail_id}"


def has_gmail(account: GoogleAccount) -> bool:
    return GOOGLE_SCOPE_GMAIL_MODIFY in account.scopes


def pick(accounts: tuple[GoogleAccount, ...], name: str | None) -> tuple[GoogleAccount, ...] | str:
    """Every shared account, or the one ``name`` names (case-folded); a plain sentence when none fits."""
    if not accounts:
        return texts.NO_ACCOUNTS
    if name is None or not name.strip():
        return accounts
    wanted = name.strip().casefold()
    found = tuple(a for a in accounts if a.name.casefold() == wanted)
    if found:
        return found
    names = ", ".join(shown_name(a) for a in accounts)
    return texts.NO_SUCH_ACCOUNT.format(name=html.escape(name.strip()[:60], quote=True), names=names)


def with_gmail(accounts: tuple[GoogleAccount, ...]) -> tuple[GoogleAccount, ...] | str:
    """The accounts whose Gmail is connected; when none is, the sentence for the first."""
    found = tuple(a for a in accounts if has_gmail(a))
    return found if found else texts.NO_GMAIL.format(account=shown_name(accounts[0]))


@dataclass(frozen=True)
class MailRef:
    account: GoogleAccount
    gmail_id: str


def find_mail(accounts: tuple[GoogleAccount, ...], value: str) -> MailRef | None:
    """The account and Gmail id a shown mail id names, among ``accounts`` only; ``None`` for anything else."""
    short, sep, gmail_id = value.strip().partition(":")
    if not sep or not _GMAIL_ID.fullmatch(gmail_id):
        return None
    found = [a for a in accounts if short_of(a) == short.lower()]
    return MailRef(found[0], gmail_id) if len(found) == 1 and has_gmail(found[0]) else None


# Google Drive (task 6): a file id is shown and taken as ``<account short>:<drive file id>`` the same way.

def has_drive(account: GoogleAccount) -> bool:
    return GOOGLE_SCOPE_DRIVE_FILE in account.scopes


def with_drive(accounts: tuple[GoogleAccount, ...]) -> tuple[GoogleAccount, ...] | str:
    """The accounts whose Drive is connected; when none is, the sentence for the first."""
    found = tuple(a for a in accounts if has_drive(a))
    return found if found else texts.NO_DRIVE.format(account=shown_name(accounts[0]))


def drive_id(account: GoogleAccount, file_id: str) -> str:
    return f"{short_of(account)}:{file_id}"


@dataclass(frozen=True)
class DriveRef:
    account: GoogleAccount
    file_id: str


def find_drive(accounts: tuple[GoogleAccount, ...], value: str) -> DriveRef | None:
    """The account and Drive id a shown file id names, among ``accounts`` only; ``None`` for anything else."""
    short, sep, file_id = value.strip().partition(":")
    if not sep or not _DRIVE_ID.fullmatch(file_id):
        return None
    found = [a for a in accounts if short_of(a) == short.lower()]
    return DriveRef(found[0], file_id) if len(found) == 1 and has_drive(found[0]) else None
