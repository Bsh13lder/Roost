"""``MailTools``: ``mail_search``, ``mail_read`` and ``mail_attachment`` for a bot the owner switched on for a
Google account (Google mail and Drive, task 3), and the sorting tools ``mail_label``, ``mail_archive``, ``mail_mark``
and ``mail_trash`` (task 4, ``mail_sort.py``) when it is given the Gmail writes and the chat to post Undo lines in.

Only the accounts this bot may use are ever looked at, and a mail id names one of them. Everything that came with a
mail reaches the model escaped and taints the run. A sign-in Google ended reads as the plain "needs you to sign in
again" line; in a routine's run it is said once per expiry (``expired_told_at``), and later runs hear a quieter
line that tells the bot not to repeat it, so the routine's Report carries it once."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.approvals.models import PendingCall
from roost.constants import MAIL_FETCH_CONCURRENCY, MAIL_QUERY_MAX_CHARS, MAIL_SEARCH_DEFAULT, MAIL_SEARCH_MAX
from roost.files.store import ChatFileStore
from roost.google import texts
from roost.google.accounts_pick import find_mail, pick, shown_name, with_gmail
from roost.google.gmail import Gmail, NoSuchMail, head_of
from roost.google.mail_changes import GmailChanges
from roost.google.mail_compose import ContactsFn, MailCompose
from roost.google.mail_files import keep_attachment
from roost.google.mail_send import GmailOutbox
from roost.google.mail_sort import MailSort
from roost.google.mail_view import FoundMail, read_text, search_text
from roost.google.models import GoogleAccount, GoogleRefused, NeedsSignIn, NoSuchGoogleAccount
from roost.google.store import GoogleStore
from roost.google.tokens import AccessTokens
from roost.google.tool_specs import MAIL_CHANGE_NAMES, MAIL_COMPOSE_NAMES, MAIL_READ_NAMES
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome
from roost.talk.store import TalkStore

logger = logging.getLogger(__name__)
_ACTIVITY = {"mail_search": "searching your mail", "mail_read": "reading a mail",
             "mail_attachment": "keeping a mail's attachment", "mail_label": "labelling your mail",
             "mail_archive": "archiving your mail", "mail_mark": "marking your mail",
             "mail_trash": "moving your mail to the trash", "mail_draft": "writing a draft",
             "mail_send": "sending a mail"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    account: str | None = Field(default=None, max_length=200)


class SearchArgs(_Strict):
    query: str = Field(max_length=MAIL_QUERY_MAX_CHARS)
    max: int | None = None


class ReadArgs(_Strict):
    id: str = Field(min_length=1, max_length=200)


class AttachmentArgs(ReadArgs):
    part: int


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class _Refusal(GoogleRefused):
    """A plain sentence (an account's sign-in to renew, no such account): a ``GoogleRefused``, so the sorting tools
    can say it for one account of a call and carry on with the others."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def _said(exc: Exception) -> str:
    if isinstance(exc, _Refusal):
        return exc.text
    return texts.NO_SUCH_MAIL if isinstance(exc, NoSuchMail) else str(exc)


class MailTools:
    names: frozenset[str] = MAIL_READ_NAMES | MAIL_CHANGE_NAMES | MAIL_COMPOSE_NAMES

    def __init__(self, store: GoogleStore, tokens: AccessTokens, gmail: Gmail, files: ChatFileStore, *,
                 now: Callable[[], str] = _utc_now, changes: GmailChanges | None = None,
                 talk: TalkStore | None = None, events: Any = None, outbox: GmailOutbox | None = None,
                 contacts: ContactsFn | None = None) -> None:
        self._store, self._tokens, self._gmail, self._files, self._now = store, tokens, gmail, files, now
        self._sort = (MailSort(gmail, changes, self._accounts, self._token, talk, events)
                      if changes is not None and talk is not None and events is not None else None)
        self._compose = (MailCompose(gmail, outbox, self._accounts, self._token, contacts)
                         if outbox is not None else None)

    def activity(self, name: str) -> str:
        return _ACTIVITY.get(name, "reading your mail")

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        if name in MAIL_CHANGE_NAMES:
            return await self._changed(lambda sort: sort.run(name, arguments, ctx))
        if name in MAIL_COMPOSE_NAMES:
            return await self._composed(lambda compose: compose.run(name, arguments, ctx))
        try:
            if name == "mail_search":
                return await self._search(arguments, ctx)
            if name == "mail_read":
                return await self._read(arguments, ctx)
            return await self._attachment(arguments, ctx)
        except _Refusal as exc:
            return ToolOutcome(exc.text)
        except NoSuchMail:
            return ToolOutcome(texts.NO_SUCH_MAIL)
        except GoogleRefused as exc:
            return ToolOutcome(str(exc))

    async def _changed(self, call: Callable[[MailSort], Any]) -> ToolOutcome:
        """A sorting call, its refusal as one sentence (nothing ran)."""
        if self._sort is None:
            return ToolOutcome(texts.NO_CHANGE_HERE, failed=True)
        try:
            return await call(self._sort)
        except (_Refusal, NoSuchMail, GoogleRefused) as exc:
            return ToolOutcome(_said(exc), failed=True)

    async def _composed(self, call: Callable[[MailCompose], Any]) -> ToolOutcome:
        """A draft or a send, its refusal as one sentence (nothing was saved or sent)."""
        if self._compose is None:
            return ToolOutcome(texts.NO_CHANGE_HERE, failed=True)
        try:
            return await call(self._compose)
        except (_Refusal, NoSuchMail, GoogleRefused) as exc:
            return ToolOutcome(_said(exc), failed=True)

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | str | None:
        """The Trash or Send card's step, or the sentence that refuses it before any card."""
        handler: MailSort | MailCompose | None = (self._sort if name in MAIL_CHANGE_NAMES
                                                  else self._compose if name in MAIL_COMPOSE_NAMES else None)
        if handler is None:
            return None
        try:
            return await handler.prepare(name, arguments, ctx)
        except (_Refusal, NoSuchMail, GoogleRefused) as exc:
            return _said(exc)

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A stored step after the owner's OK (a card's Yes, an accepted plan, Do it on a skip)."""
        if name in MAIL_CHANGE_NAMES:
            return await self._changed(lambda sort: sort.execute(name, resolved, ctx))
        if name in MAIL_COMPOSE_NAMES:
            return await self._composed(lambda compose: compose.execute(name, resolved, ctx))
        return await self.run(name, resolved, ctx)

    async def _accounts(self, ctx: RecordContext, name: str | None) -> tuple[GoogleAccount, ...]:
        picked = pick(await self._store.for_bot(ctx.user_id, ctx.bot_id), name)
        found = with_gmail(picked) if not isinstance(picked, str) else picked
        if isinstance(found, str):
            raise _Refusal(found)
        return found

    async def _token(self, ctx: RecordContext, account: GoogleAccount) -> str:
        try:
            return await self._tokens.token_for(ctx.user_id, account.id)
        except NeedsSignIn as exc:
            raise _Refusal(await self._sign_in_line(ctx, account, str(exc))) from None
        except NoSuchGoogleAccount:
            raise _Refusal(texts.NO_SUCH_MAIL) from None

    async def _sign_in_line(self, ctx: RecordContext, account: GoogleAccount, line: str) -> str:
        """Your own chat always hears it; a routine's run hears it once per expiry, then the quieter line."""
        if not ctx.from_routine:
            return line
        if account.expired_told_at is not None:
            return texts.STILL_SIGNED_OUT.format(name=shown_name(account))
        await self._store.mark(ctx.user_id, account.id, expired_told_at=self._now())
        return line

    async def _search(self, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            args = SearchArgs.model_validate(arguments)
        except ValidationError:
            return ToolOutcome(texts.BAD_SEARCH.format(max=MAIL_SEARCH_MAX))
        limit = max(1, min(args.max or MAIL_SEARCH_DEFAULT, MAIL_SEARCH_MAX))
        found: list[FoundMail] = []
        notes: list[str] = []
        for account in await self._accounts(ctx, args.account):
            try:
                found.extend(await self._search_one(ctx, account, args.query.strip(), limit))
            except _Refusal as exc:   # one account's sign-in or answer never hides the others' mail
                notes.append(exc.text)
            except GoogleRefused as exc:
                notes.append(str(exc))
        found.sort(key=lambda f: f.head.when or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        return ToolOutcome(search_text(found[:limit], notes), tainted=bool(found))

    async def _search_one(self, ctx: RecordContext, account: GoogleAccount, query: str,
                          limit: int) -> list[FoundMail]:
        token = await self._token(ctx, account)
        ids = await self._gmail.search_ids(token, query, limit)
        if not ids:
            return []
        gate = asyncio.Semaphore(MAIL_FETCH_CONCURRENCY)

        async def light(gmail_id: str) -> dict[str, Any] | None:
            async with gate:
                try:
                    return await self._gmail.message(token, gmail_id, light=True)
                except NoSuchMail:   # gone since the list was made
                    return None

        messages = await asyncio.gather(*(light(i) for i in ids))
        labels = await self._gmail.labels(token)
        return [FoundMail(account, head_of(m), labels) for m in messages if m is not None]

    async def _read(self, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            args = ReadArgs.model_validate(arguments)
        except ValidationError:
            return ToolOutcome(texts.BAD_READ)
        ref = find_mail(await self._accounts(ctx, args.account), args.id)
        if ref is None:
            return ToolOutcome(texts.NO_SUCH_MAIL)
        message = await self._gmail.message(await self._token(ctx, ref.account), ref.gmail_id)
        return ToolOutcome(read_text(ref.account, message), tainted=True)

    async def _attachment(self, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        try:
            args = AttachmentArgs.model_validate(arguments)
        except ValidationError:
            return ToolOutcome(texts.BAD_ATTACHMENT)
        ref = find_mail(await self._accounts(ctx, args.account), args.id)
        if ref is None:
            return ToolOutcome(texts.NO_SUCH_MAIL)
        token = await self._token(ctx, ref.account)
        return await keep_attachment(self._gmail, self._files, token, ref, args.part, ctx)
