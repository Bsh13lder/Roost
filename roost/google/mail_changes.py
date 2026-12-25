"""Gmail's writes for sorting mail (task 4): ``batchModify`` (labels, archive = remove ``INBOX``, read = remove or add
``UNREAD``), ``trash`` and ``untrash`` one message at a time, and making a label, on the fixed host.

A ``MailChange`` is one account's change and knows its exact inverse, which the chat's Undo line keeps
(``mail_activity.py``). A trash is Gmail's own trash, never a delete. Ids are checked against ``GMAIL_ID_RE`` and every
path is built here, never from a model's argument; only Google's status and short error code are logged."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from roost.constants import (
    GMAIL_BATCH_MODIFY_PATH, GMAIL_HOST, GMAIL_ID_RE, GMAIL_LABELS_PATH, GMAIL_MESSAGES_PATH, MAIL_IDS_PER_CALL_MAX,
    MAIL_LABEL_NAME_MAX,
)
from roost.google.gmail import NoSuchMail
from roost.google.http import GoogleHttp, answer_json, error_code
from roost.google.models import GoogleRefused

logger = logging.getLogger(__name__)
_GMAIL_ID = re.compile(GMAIL_ID_RE)
_LABEL_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

GMAIL_WRITE_FAILED = "Gmail didn't make that change. Try again in a moment."
BAD_LABEL_TEXT = "Gmail didn't take that label; check its name and try again."
_SYSTEM_LABELS = frozenset({"INBOX", "UNREAD"})

ChangeKind = Literal["modify", "trash", "untrash"]


@dataclass(frozen=True)
class MailChange:
    """One account's change: label ids added and removed (``modify``), or the messages trashed or untrashed."""
    account_id: str
    action: ChangeKind
    gmail_ids: tuple[str, ...]
    add: tuple[str, ...] = ()
    remove: tuple[str, ...] = ()

    def inverse(self) -> "MailChange":
        if self.action == "modify":
            return replace(self, add=self.remove, remove=self.add)
        return replace(self, action="untrash" if self.action == "trash" else "trash")

    def only(self, gmail_ids: tuple[str, ...]) -> "MailChange":
        return replace(self, gmail_ids=gmail_ids)

    def to_json(self) -> dict[str, Any]:
        return {"account_id": self.account_id, "action": self.action, "ids": list(self.gmail_ids),
                "add": list(self.add), "remove": list(self.remove)}


class _ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    account_id: str = Field(min_length=1, max_length=100)
    action: ChangeKind
    ids: list[str] = Field(min_length=1, max_length=MAIL_IDS_PER_CALL_MAX)
    add: list[str] = Field(default_factory=list, max_length=MAIL_IDS_PER_CALL_MAX)
    remove: list[str] = Field(default_factory=list, max_length=MAIL_IDS_PER_CALL_MAX)

    @field_validator("ids")
    @classmethod
    def _ids(cls, value: list[str]) -> list[str]:
        if not all(_GMAIL_ID.fullmatch(v) for v in value):
            raise ValueError("bad id")
        return value

    @field_validator("add", "remove")
    @classmethod
    def _labels(cls, value: list[str]) -> list[str]:
        if not all(_LABEL_ID.fullmatch(v) for v in value):
            raise ValueError("bad label")
        return value


def change_from_json(data: Any) -> MailChange | None:
    """A stored change (an Undo line's), checked again; ``None`` for anything that is not one."""
    try:
        parsed = _ChangeIn.model_validate(data)
    except ValidationError:
        return None
    return MailChange(parsed.account_id, parsed.action, tuple(parsed.ids), tuple(parsed.add), tuple(parsed.remove))


@dataclass(frozen=True)
class Applied:
    """The messages the change reached; ``failed``: Gmail stopped before the rest."""
    done: tuple[str, ...]
    failed: bool = False


def _checked(gmail_id: str) -> str:
    if not _GMAIL_ID.fullmatch(gmail_id):
        raise NoSuchMail(gmail_id)
    return gmail_id


class GmailChanges:
    def __init__(self, http: GoogleHttp) -> None:
        self._http = http

    async def _post(self, token: str, path: str, body: Mapping[str, Any] | None = None, *,
                    label: bool = False) -> dict[str, Any]:
        """``label``: a 400 is about a label (its name, or a label id), so it says so instead of "No such mail"."""
        response = await self._http.request("POST", GMAIL_HOST, path, token=token,
                                            json=dict(body) if body is not None else None)
        if response.status_code == 400 and label:
            logger.info("Gmail refused a label: %s", error_code(response))
            raise GoogleRefused(BAD_LABEL_TEXT)
        if response.status_code in (400, 404):
            raise NoSuchMail(path)
        if response.status_code not in (200, 204):
            logger.warning("Gmail refused a change: status %s, %s", response.status_code, error_code(response))
            raise GoogleRefused(GMAIL_WRITE_FAILED)
        return answer_json(response)

    async def make_label(self, token: str, name: str) -> str:
        """A new user label by its name; its id."""
        made = await self._post(token, GMAIL_LABELS_PATH, {
            "name": name[:MAIL_LABEL_NAME_MAX], "labelListVisibility": "labelShow", "messageListVisibility": "show"},
            label=True)
        label_id = str(made.get("id", ""))
        if not _LABEL_ID.fullmatch(label_id):
            raise GoogleRefused(GMAIL_WRITE_FAILED)
        return label_id

    async def apply(self, token: str, change: MailChange) -> Applied:
        """Labels in one batchModify (all or nothing); a trash or untrash message by message, stopping at a failure
        after which ``failed`` says the rest were not reached (a failure before any raises)."""
        ids = tuple(_checked(i) for i in change.gmail_ids)
        if change.action == "modify":
            labels = not set(change.add) | set(change.remove) <= _SYSTEM_LABELS   # a user label may be the bad part
            await self._post(token, GMAIL_BATCH_MODIFY_PATH, {
                "ids": list(ids), "addLabelIds": list(change.add), "removeLabelIds": list(change.remove)},
                label=labels)
            return Applied(ids)
        done: list[str] = []
        for gmail_id in ids:
            try:
                await self._post(token, f"{GMAIL_MESSAGES_PATH}/{gmail_id}/{change.action}")
            except (GoogleRefused, NoSuchMail):
                if not done:
                    raise
                return Applied(tuple(done), failed=True)
            done.append(gmail_id)
        return Applied(tuple(done))
