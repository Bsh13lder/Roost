"""The ``mail_activity`` line a mail change leaves in the chat, and its Undo (task 4, mirroring the Mac's
``mac_activity``).

The body is JSON ``{account_id, account, action, count, undo}``: ``undo`` is the change's exact inverse
(``MailChange.to_json``), or ``null`` once it was undone; an undo's own line says ``undid`` and has nothing to undo.
The line names the account and how many emails, never a subject or a sender. It is role ``activity``, never replayed
to a model. Only the owner's ``POST /api/mail-activity/{message_id}/undo`` runs an Undo, once; a model never can."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any, Final

from roost.events.hub import EventHub
from roost.google.gmail import NoSuchMail
from roost.google.mail_changes import GmailChanges, MailChange, change_from_json
from roost.google.models import GoogleRefused, NeedsSignIn, NoSuchGoogleAccount
from roost.talk.store import Message, MessageKind, TalkStore, message_out

if TYPE_CHECKING:
    from roost.google.wiring import GoogleParts

logger = logging.getLogger(__name__)

MAIL_ACTIVITY_KIND: Final[MessageKind] = "mail_activity"
SPENT_TEXT = "Already undone."
ACCOUNT_GONE_TEXT = "That Google account isn't connected any more, so nothing was undone."
GONE_TEXT = "Gmail doesn't have those emails any more, so nothing was undone."
PART_TEXT = "Gmail stopped part way through, so some emails weren't changed back. Try Undo again in a moment."
FALLBACK_LINE = "Changed some emails"

_DONE = {"archive": "Archived {n}", "label": "Labelled {n}", "mark_read": "Marked {n} read",
         "mark_unread": "Marked {n} unread", "trash": "Moved {n} to the trash"}


def emails(count: int) -> str:
    return f"{count} email" if count == 1 else f"{count} emails"


def activity_body(account_id: str, account: str, action: str, count: int, undo: MailChange | None,
                  *, undid: str | None = None) -> str:
    data: dict[str, Any] = {"account_id": account_id, "account": account, "action": action, "count": count,
                            "undo": None if undo is None else undo.to_json()}
    if undid is not None:
        data["undid"] = undid
    return json.dumps(data)


def done_words(action: str, count: int) -> str:
    """"Archived 12 emails" (the change, without its account)."""
    pattern = _DONE.get(action)
    return pattern.format(n=emails(count)) if pattern is not None else FALLBACK_LINE


def mail_activity_line(body: str) -> str:
    """The sentence for a stored line ("Archived 12 emails · Work"), without the Undo button."""
    try:
        data = json.loads(body)
        action, count, account = str(data["action"]), int(data["count"]), " ".join(str(data["account"]).split())
    except (ValueError, KeyError, TypeError, AttributeError):
        return FALLBACK_LINE
    if action == "undo":
        return f"Undid: {done_words(str(data.get('undid', '')), count)} · {account}"
    return f"{done_words(action, count)} · {account}"


async def post_mail_activity(talk: TalkStore, events: EventHub, user_id: str, thread_id: str, bot_id: str,
                             body: str) -> Message:
    """Store the line (role ``activity``) and publish it."""
    message = await talk.add_message(user_id, thread_id, role="activity", body=body, kind=MAIL_ACTIVITY_KIND,
                                     author_bot_id=bot_id)
    await events.publish(user_id, {"type": "message", "thread_id": thread_id, "message": message_out(message)})
    return message


class UndoRefused(Exception):
    """A plain-sentence reason the undo did not happen (409); ``away``: Gmail didn't answer (503)."""

    def __init__(self, text: str, *, away: bool = False) -> None:
        super().__init__(text)
        self.away = away


def _line_data(line: Message | None) -> dict[str, Any] | None:
    if line is None or line.kind != MAIL_ACTIVITY_KIND or line.role != "activity" or line.author_bot_id is None:
        return None
    try:
        data = json.loads(line.body)
    except ValueError:
        return None
    return data if isinstance(data, dict) and "action" in data and "account_id" in data else None


class MailUndo:
    def __init__(self, parts: "GoogleParts", talk: TalkStore, events: EventHub) -> None:
        self._parts, self._talk, self._events = parts, talk, events
        self._changes = GmailChanges(parts.http)

    async def undo(self, user_id: str, message_id: str) -> Message | None:
        """Run a line's Undo once; ``None`` for no such line of this user's (a 404)."""
        line = await self._talk.get_message(user_id, message_id)
        data = _line_data(line)
        if line is None or data is None:
            return None
        if not data.get("undo"):
            raise UndoRefused(SPENT_TEXT)
        change = change_from_json(data["undo"])
        if change is None or change.account_id != data["account_id"]:
            return None
        await self._talk.replace_body(user_id, line.id, json.dumps({**data, "undo": None}))   # claimed: Undo runs once
        try:
            await self._run(user_id, change)
        except UndoRefused:
            await self._talk.replace_body(user_id, line.id, line.body)     # nothing changed: the Undo stays
            raise
        said = activity_body(change.account_id, str(data.get("account", "")), "undo", int(data.get("count", 0)),
                             None, undid=str(data["action"]))
        return await post_mail_activity(self._talk, self._events, user_id, line.thread_id, line.author_bot_id or "",
                                        said)

    async def _run(self, user_id: str, change: MailChange) -> None:
        account = await self._parts.store.account(user_id, change.account_id)
        if account is None:
            raise UndoRefused(ACCOUNT_GONE_TEXT)
        try:
            token = await self._parts.tokens.token_for(user_id, account.id)
            applied = await self._changes.apply(token, change)
        except NeedsSignIn as exc:
            raise UndoRefused(str(exc)) from None
        except NoSuchGoogleAccount:
            raise UndoRefused(ACCOUNT_GONE_TEXT) from None
        except NoSuchMail:
            raise UndoRefused(GONE_TEXT) from None
        except GoogleRefused as exc:     # a sign-in to renew, or Gmail away: one plain sentence
            logger.info("A mail undo was refused for user %s", user_id)
            raise UndoRefused(str(exc), away=True) from None
        if applied.failed:      # trying again is safe: a message already back stays back
            raise UndoRefused(PART_TEXT, away=True)
