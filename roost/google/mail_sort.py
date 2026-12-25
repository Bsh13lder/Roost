"""``MailSort``: ``mail_label``, ``mail_archive``, ``mail_mark`` and ``mail_trash`` for ``MailTools`` (task 4).

Every id names a mail among the bot's own accounts (``find_mail``); a call takes at most ``MAIL_IDS_PER_CALL_MAX``
ids and a run changes at most ``MAIL_CHANGES_PER_RUN_MAX`` mails. Each change that ran posts one ``mail_activity``
line per account with its exact inverse, which only the owner's Undo runs. ``mail_trash`` never runs from a model's
call: ``prepare`` builds its card (Account, How many, up to ``MAIL_TRASH_LISTED_MAX`` "From · Subject" lines and
"and N more") and ``execute`` runs the stored, resolved step after the owner's Yes (or Do it on a kept skip).

Errors reach the bot as one plain sentence: the account helpers raise ``MailTools``' own refusal, and everything here
raises ``GoogleRefused`` or ``NoSuchMail``, which ``MailTools.run`` turns into words."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.approvals.models import PendingCall
from roost.constants import (
    APPROVAL_TITLE_MAX_CHARS, MAIL_CHANGES_PER_RUN_MAX, MAIL_FETCH_CONCURRENCY, MAIL_IDS_PER_CALL_MAX,
    MAIL_INBOX_LABEL, MAIL_LABEL_NAME_MAX, MAIL_LABELS_PER_CALL_MAX, MAIL_LABELS_REFUSED, MAIL_RUNS_COUNTED_MAX,
    MAIL_SENDER_SHOWN_MAX, MAIL_SUBJECT_SHOWN_MAX, MAIL_TRASH_LISTED_MAX, MAIL_UNREAD_LABEL,
)
from roost.desk.card_redact import hide_card_numbers
from roost.events.hub import EventHub
from roost.google import texts
from roost.google.accounts_pick import MailRef, find_mail
from roost.google.gmail import Gmail, NoSuchMail, head_of
from roost.google.mail_activity import activity_body, done_words, emails, post_mail_activity
from roost.google.mail_changes import Applied, GmailChanges, MailChange
from roost.google.models import GoogleAccount, GoogleRefused
from roost.google.tool_specs import MAIL_TRASH
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome
from roost.talk.store import TalkStore

AccountsFn = Callable[[RecordContext, "str | None"], Awaitable[tuple[GoogleAccount, ...]]]
TokenFn = Callable[[RecordContext, GoogleAccount], Awaitable[str]]


class _Ids(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    ids: list[str] = Field(min_length=1)
    account: str | None = Field(default=None, max_length=200)


class _Mark(_Ids):
    read: bool


class _Label(_Ids):
    add: list[str] = Field(default_factory=list, max_length=MAIL_LABELS_PER_CALL_MAX)
    remove: list[str] = Field(default_factory=list, max_length=MAIL_LABELS_PER_CALL_MAX)


class StoredTrash(BaseModel):
    """A Trash card's stored step: the account and the Gmail ids Yes trashes (the rest are its shown rows)."""
    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    account_id: str = Field(min_length=1, max_length=100)
    gmail_ids: list[str] = Field(min_length=1, max_length=MAIL_IDS_PER_CALL_MAX)


_MODELS: dict[str, type[_Ids]] = {"mail_label": _Label, "mail_mark": _Mark, "mail_archive": _Ids, MAIL_TRASH: _Ids}


class Refused(GoogleRefused):
    """A plain sentence for the bot: nothing ran."""


def _parsed(name: str, arguments: dict[str, Any]) -> _Ids:
    try:
        args = _MODELS[name].model_validate(arguments)
    except ValidationError:
        bad = texts.BAD_LABELS.format(max=MAIL_LABELS_PER_CALL_MAX, chars=MAIL_LABEL_NAME_MAX)
        raise Refused(bad if name == "mail_label" else texts.BAD_IDS) from None
    if len(args.ids) > MAIL_IDS_PER_CALL_MAX:
        raise Refused(texts.TOO_MANY_IDS.format(max=MAIL_IDS_PER_CALL_MAX))
    return args


def _label_names(args: _Label) -> tuple[tuple[str, ...], tuple[str, ...]]:
    add, remove = (tuple(dict.fromkeys(" ".join(n.split()) for n in names)) for names in (args.add, args.remove))
    names = (*add, *remove)
    if not names or any(not n or len(n) > MAIL_LABEL_NAME_MAX for n in names):
        raise Refused(texts.BAD_LABELS.format(max=MAIL_LABELS_PER_CALL_MAX, chars=MAIL_LABEL_NAME_MAX))
    if any(n.upper() in MAIL_LABELS_REFUSED for n in names):
        raise Refused(texts.LABEL_REFUSED)
    return add, remove


class RunCounts:
    """The mails each run changed, for the per-run cap; the oldest runs are dropped past ``MAIL_RUNS_COUNTED_MAX``."""

    def __init__(self) -> None:
        self._counts: OrderedDict[str, int] = OrderedDict()

    def fits(self, run_id: str | None, count: int) -> bool:
        return run_id is None or self._counts.get(run_id, 0) + count <= MAIL_CHANGES_PER_RUN_MAX

    def add(self, run_id: str | None, count: int) -> None:
        if run_id is None:
            return
        self._counts[run_id] = self._counts.pop(run_id, 0) + count
        while len(self._counts) > MAIL_RUNS_COUNTED_MAX:
            self._counts.popitem(last=False)


@dataclass(frozen=True)
class _Group:
    account: GoogleAccount
    gmail_ids: tuple[str, ...]


def _grouped(refs: list[MailRef]) -> tuple[_Group, ...]:
    by_account: dict[str, list[str]] = {}
    accounts: dict[str, GoogleAccount] = {}
    for ref in refs:
        accounts[ref.account.id] = ref.account
        found = by_account.setdefault(ref.account.id, [])
        if ref.gmail_id not in found:
            found.append(ref.gmail_id)
    return tuple(_Group(accounts[i], tuple(ids)) for i, ids in by_account.items())


def _clip(text: str, limit: int) -> str:
    words = " ".join(hide_card_numbers(text).split())
    return words if len(words) <= limit else words[: limit - 1].rstrip() + "…"


def trash_line(message: dict[str, Any]) -> str:
    """"Ana López · Your December invoice": the sender's name (else address) and the subject, cut and card-safe."""
    head = head_of(message)
    name, address = parseaddr(head.sender)
    sender = _clip(name or address or head.sender, MAIL_SENDER_SHOWN_MAX) or texts.NO_SENDER
    return f"{sender} · {_clip(head.subject, MAIL_SUBJECT_SHOWN_MAX) or texts.NO_SUBJECT}"


class MailSort:
    def __init__(self, gmail: Gmail, changes: GmailChanges, accounts: AccountsFn, token: TokenFn,
                 talk: TalkStore, events: EventHub) -> None:
        self._gmail, self._changes, self._accounts, self._token = gmail, changes, accounts, token
        self._talk, self._events = talk, events
        self._runs = RunCounts()

    async def _groups(self, ctx: RecordContext, args: _Ids) -> tuple[_Group, ...]:
        accounts = await self._accounts(ctx, args.account)
        refs = [find_mail(accounts, value) for value in args.ids]
        if any(ref is None for ref in refs):
            raise NoSuchMail("id")
        return _grouped([ref for ref in refs if ref is not None])

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """Label, archive or mark; a model's ``mail_trash`` never runs here (only its card's Yes does)."""
        if name == MAIL_TRASH:
            return ToolOutcome(texts.TRASH_ASKS, failed=True)
        args = _parsed(name, arguments)
        labels = _label_names(args) if isinstance(args, _Label) else None
        groups = await self._groups(ctx, args)
        count = sum(len(g.gmail_ids) for g in groups)
        if not self._runs.fits(ctx.run_id, count):
            raise Refused(texts.TOO_MUCH_FOR_RUN)
        if len(groups) == 1:          # one account: its refusal is the whole answer
            return ToolOutcome(await self._one(name, args, labels, groups[0], ctx))
        said = [await self._each(name, args, labels, group, ctx) for group in groups]
        return ToolOutcome(" ".join(text for text, _ in said), failed=not any(ran for _, ran in said))

    async def _each(self, name: str, args: _Ids, labels: tuple[tuple[str, ...], tuple[str, ...]] | None,
                    group: _Group, ctx: RecordContext) -> tuple[str, bool]:
        """One account's change and whether it ran: a failure says what didn't run there, never undoing what another
        account's change already did."""
        try:
            return await self._one(name, args, labels, group, ctx), True
        except (NoSuchMail, GoogleRefused) as exc:
            reason = texts.NO_SUCH_MAIL if isinstance(exc, NoSuchMail) else str(exc)
            return texts.NOT_CHANGED_IN.format(account=group.account.name, reason=reason), False

    async def _one(self, name: str, args: _Ids, labels: tuple[tuple[str, ...], tuple[str, ...]] | None,
                   group: _Group, ctx: RecordContext) -> str:
        token = await self._token(ctx, group.account)
        if labels is not None:
            add, remove = await self._label_ids(token, labels)
            action = "label"
        elif isinstance(args, _Mark):
            add, remove = ((), (MAIL_UNREAD_LABEL,)) if args.read else ((MAIL_UNREAD_LABEL,), ())
            action = "mark_read" if args.read else "mark_unread"
        else:
            add, remove, action = (), (MAIL_INBOX_LABEL,), "archive"
        change = MailChange(group.account.id, "modify", group.gmail_ids, add, remove)
        return await self._applied(token, change, action, group.account, ctx)

    async def _label_ids(self, token: str, labels: tuple[tuple[str, ...], tuple[str, ...]]
                         ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The ids of the names to add (a missing one is made) and to remove (a missing one has nothing to remove)."""
        known = {label_name.casefold(): label_id for label_id, label_name in (await self._gmail.labels(token)).items()}
        add = [known.get(n.casefold()) or await self._changes.make_label(token, n) for n in labels[0]]
        remove = [known[n.casefold()] for n in labels[1] if n.casefold() in known]
        return tuple(dict.fromkeys(add)), tuple(i for i in dict.fromkeys(remove) if i not in add)

    async def _applied(self, token: str, change: MailChange, action: str, account: GoogleAccount,
                       ctx: RecordContext) -> str:
        applied: Applied = await self._changes.apply(token, change)
        self._runs.add(ctx.run_id, len(applied.done))
        text = texts.CHANGED.format(done=done_words(action, len(applied.done)), account=account.name)
        if ctx.thread_id is not None:
            undo = change.only(applied.done).inverse()
            body = activity_body(account.id, account.name, action, len(applied.done), undo)
            await post_mail_activity(self._talk, self._events, ctx.user_id, ctx.thread_id, ctx.bot_id, body)
            text += texts.CHANGED_UNDO
        if applied.failed:
            text += texts.CHANGED_PART.format(left=emails(len(change.gmail_ids) - len(applied.done)))
        return text

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | None:
        """The Trash card's step; ``None`` for the other tools (their card shows their own arguments)."""
        if name != MAIL_TRASH:
            return None
        groups = await self._groups(ctx, _parsed(name, arguments))
        if len(groups) != 1:
            raise Refused(texts.ONE_ACCOUNT)
        [group] = groups
        token = await self._token(ctx, group.account)
        gate = asyncio.Semaphore(MAIL_FETCH_CONCURRENCY)

        async def line(gmail_id: str) -> str:
            async with gate:
                return trash_line(await self._gmail.message(token, gmail_id, light=True))

        lines = list(await asyncio.gather(*(line(i) for i in group.gmail_ids[:MAIL_TRASH_LISTED_MAX])))
        more = len(group.gmail_ids) - len(lines)
        if more > 0:
            lines.append(texts.MORE_MAILS.format(n=more))
        title = texts.TRASH_TITLE.format(emails=emails(len(group.gmail_ids)), account=group.account.name)
        stored = {"account": group.account.name, "how_many": len(group.gmail_ids), "mails": lines,
                  "account_id": group.account.id, "gmail_ids": list(group.gmail_ids)}
        return PendingCall(tool=MAIL_TRASH, arguments=stored, topic="mail", title=title[:APPROVAL_TITLE_MAX_CHARS],
                           tainted_basis=True)   # its rows always carry senders and subjects from outside

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A stored step after the owner's OK: Trash moves exactly the card's mails; the others run as asked."""
        if name != MAIL_TRASH:
            return await self.run(name, resolved, ctx)
        try:
            stored = StoredTrash.model_validate(resolved)
        except ValidationError:
            return ToolOutcome(texts.NO_SUCH_MAIL, failed=True)
        account = next((a for a in await self._accounts(ctx, None) if a.id == stored.account_id), None)
        if account is None:          # no longer shared with this bot, or Gmail no longer connected
            return ToolOutcome(texts.NO_SUCH_MAIL, failed=True)
        token = await self._token(ctx, account)
        change = MailChange(account.id, "trash", tuple(dict.fromkeys(stored.gmail_ids)))
        return ToolOutcome(await self._applied(token, change, "trash", account, ctx))
