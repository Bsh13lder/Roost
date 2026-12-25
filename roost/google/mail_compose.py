"""``MailCompose``: ``mail_draft`` and ``mail_send`` for ``MailTools`` (Google mail and Drive, task 5).

``mail_draft`` saves a Gmail draft and follows the approval mode like any write. ``mail_send`` never runs from a
model's call: ``prepare`` builds the Send card's step (From, To, Cc, Subject, Message, with the built message's exact
bytes hidden beside them) and ``execute`` sends exactly those bytes after the owner's Yes, the owner-chat reviewer's
``fits`` or Do it on a kept skip. A reply (``reply_to``) goes from the account the mail came to, in its thread.

Errors reach the bot as one plain sentence: everything here raises ``GoogleRefused`` or ``NoSuchMail``, which
``MailTools`` turns into words."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.approvals.models import PendingCall
from roost.constants import MAIL_SEND_TEXT_MAX_CHARS
from roost.google import texts
from roost.google.accounts_pick import find_mail, shown_name
from roost.google.gmail import Gmail, NoSuchMail
from roost.google.mail_send import (
    GmailOutbox, MailRefused, ReplyHead, as_contact, build_mime, checked_recipients, checked_subject, encode_raw,
    reply_head, reply_subject,
)
from roost.google.models import GoogleAccount
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome

AccountsFn = Callable[[RecordContext, "str | None"], Awaitable[tuple[GoogleAccount, ...]]]
TokenFn = Callable[[RecordContext, GoogleAccount], Awaitable[str]]
# The addresses you gave yourself: only those in your own untainted messages in this chat.
ContactsFn = Callable[[RecordContext], Awaitable[frozenset[str]]]
CONTACT_FLOOR = "contact"

MAIL_DRAFT = "mail_draft"
MAIL_SEND = "mail_send"
_LIST_MAX = 50          # a bound on the lists pydantic reads; the recipients' own cap is MAIL_RECIPIENTS_MAX
_RAW_MAX = 4 * MAIL_SEND_TEXT_MAX_CHARS + 20_000


class ComposeArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    to: list[str] = Field(max_length=_LIST_MAX)
    cc: list[str] = Field(default_factory=list, max_length=_LIST_MAX)
    subject: str = Field(max_length=2_000)
    text: str
    account: str | None = Field(default=None, max_length=200)
    reply_to: str | None = Field(default=None, max_length=200)


class StoredSend(BaseModel):
    """A Send card's stored step: what its rows show and the exact bytes its Yes sends."""
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    sender: str = Field(alias="from", min_length=3, max_length=300)
    to: str = Field(min_length=3, max_length=3_000)
    account_id: str = Field(min_length=1, max_length=100)
    raw: str = Field(min_length=1, max_length=_RAW_MAX)
    thread_id: str = Field(default="", max_length=100)


@dataclass(frozen=True)
class Composed:
    account: GoogleAccount
    to: tuple[str, ...]
    cc: tuple[str, ...]
    subject: str
    text: str
    raw: str
    thread_id: str | None
    answers: frozenset[str] = frozenset()

    def stored(self) -> dict[str, Any]:
        """The card's arguments: the five shown rows, then the account's id, the bytes and the thread (hidden)."""
        return {"from": self.account.email, "to": ", ".join(self.to), "cc": ", ".join(self.cc),
                "subject": self.subject, "message": self.text, "account_id": self.account.id, "raw": self.raw,
                "thread_id": self.thread_id or ""}


def _parsed(arguments: dict[str, Any]) -> ComposeArgs:
    try:
        args = ComposeArgs.model_validate(arguments)
    except ValidationError:
        raise MailRefused(texts.BAD_COMPOSE) from None
    if len(args.text) > MAIL_SEND_TEXT_MAX_CHARS:
        raise MailRefused(texts.TEXT_TOO_LONG.format(max=MAIL_SEND_TEXT_MAX_CHARS))
    return args


class MailCompose:
    def __init__(self, gmail: Gmail, outbox: GmailOutbox, accounts: AccountsFn, token: TokenFn,
                 contacts: ContactsFn | None = None) -> None:
        self._gmail, self._outbox, self._accounts, self._token = gmail, outbox, accounts, token
        self._contacts = contacts

    async def _from(self, ctx: RecordContext, args: ComposeArgs) -> tuple[GoogleAccount, ReplyHead | None]:
        """The account the mail goes from and, for a reply, the threading of the mail it answers."""
        if args.reply_to is None:
            accounts = await self._accounts(ctx, args.account)
            if len(accounts) != 1:
                names = ", ".join(shown_name(a) for a in accounts)
                raise MailRefused(texts.PICK_SEND_ACCOUNT.format(names=names))
            return accounts[0], None
        ref = find_mail(await self._accounts(ctx, None), args.reply_to)
        if ref is None:
            raise NoSuchMail("reply_to")
        if args.account is not None and args.account.strip().casefold() != ref.account.name.casefold():
            raise MailRefused(texts.REPLY_ACCOUNT)
        message = await self._gmail.message(await self._token(ctx, ref.account), ref.gmail_id, light=True)
        head = reply_head(message)
        if head is None:
            raise MailRefused(texts.CANT_ANSWER)
        return ref.account, head

    async def compose(self, arguments: dict[str, Any], ctx: RecordContext) -> Composed:
        args = _parsed(arguments)
        to, cc = checked_recipients(args.to, args.cc)
        subject = checked_subject(args.subject)
        account, head = await self._from(ctx, args)
        if head is not None:
            subject = reply_subject(subject, head)
        raw = encode_raw(build_mime(account.email, to, cc, subject, args.text, head))
        return Composed(account, to, cc, subject, args.text, raw, head.thread_id if head else None,
                        head.answers if head else frozenset())

    async def _all_yours(self, composed: Composed, ctx: RecordContext) -> bool:
        """Every To and Cc address is in your own messages in this chat, or (a reply) is the answered mail's own From
        or Reply-To."""
        known = (await self._contacts(ctx) if self._contacts is not None else frozenset()) | composed.answers
        return all(as_contact(address) in known for address in (*composed.to, *composed.cc))

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | None:
        """The Send card's step; ``None`` for a draft (its card shows its own arguments)."""
        if name != MAIL_SEND:
            return None
        composed = await self.compose(arguments, ctx)
        # An address you never gave is the contact floor: the card always shows, and no reviewer is asked.
        floor = None if await self._all_yours(composed, ctx) else CONTACT_FLOOR
        return PendingCall(tool=MAIL_SEND, arguments=composed.stored(), topic="mail", title=texts.SEND_TITLE,
                           tainted_basis=ctx.tainted, floor=floor)

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A draft is saved; a model's ``mail_send`` never sends here (only its card's step does)."""
        if name == MAIL_SEND:
            return ToolOutcome(texts.SEND_ASKS, failed=True)
        composed = await self.compose(arguments, ctx)
        await self._outbox.draft(await self._token(ctx, composed.account), composed.raw, composed.thread_id)
        return ToolOutcome(texts.DRAFT_SAVED.format(account=shown_name(composed.account)))

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A stored step after the owner's OK: a Send sends exactly the card's bytes, from the card's account."""
        if name != MAIL_SEND:
            return await self.run(name, resolved, ctx)
        try:
            stored = StoredSend.model_validate(resolved)
        except ValidationError:
            return ToolOutcome(texts.SEND_NOT_STORED, failed=True)
        accounts = await self._accounts(ctx, None)
        account = next((a for a in accounts if a.id == stored.account_id and a.email == stored.sender), None)
        if account is None:          # no longer shared with this bot, or Gmail no longer connected
            return ToolOutcome(texts.SEND_ACCOUNT_GONE, failed=True)
        await self._outbox.send(await self._token(ctx, account), stored.raw, stored.thread_id or None)
        return ToolOutcome(texts.SENT.format(to=stored.to, account=shown_name(account)))

