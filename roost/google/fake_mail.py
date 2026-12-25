"""A small canned Gmail for the scripted Google (``ROOST_GOOGLE=fake``) and the tests: list, get and
attachments.get under ``/gmail/v1/users/me/``, and (task 4) batchModify, trash, untrash and making a label, answered
only for the fake access token. Every message is an invented one (``example.com`` addresses); nothing here is a real
mailbox. The canned messages never change: what sorting did is kept apart in the box's ``MailboxState``."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

import httpx

from roost.constants import (
    GMAIL_BATCH_MODIFY_PATH, GMAIL_DRAFTS_PATH, GMAIL_LABELS_PATH, GMAIL_MESSAGES_PATH, GMAIL_SEND_PATH,
)

_BASE = "/gmail/v1/users/me/"
_LABELS = ({"id": "INBOX", "name": "INBOX"}, {"id": "UNREAD", "name": "UNREAD"},
           {"id": "Label_1", "name": "Bills"})


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


@dataclass(frozen=True)
class FakeAttachment:
    name: str
    data: bytes
    mime: str = "application/octet-stream"


def _part(mime: str, data: bytes) -> dict[str, Any]:
    return {"mimeType": mime, "filename": "", "headers": [{"name": "Content-Type", "value": f"{mime}; charset=utf-8"}],
            "body": {"size": len(data), "data": b64url(data)}}


def fake_message(gid: str, *, sender: str, subject: str, when_ms: int, to: str = "owner@example.com",
                 plain: str | None = None, html: str | None = None, attachments: tuple[FakeAttachment, ...] = (),
                 labels: tuple[str, ...] = ("INBOX",), references: str = "") -> dict[str, Any]:
    """A message in Gmail's ``format=full`` shape; an attachment's bytes are served by ``FakeMailbox``."""
    texts = (("text/plain", plain), ("text/html", html))
    parts = [_part(mime, text.encode()) for mime, text in texts if text is not None]
    parts += [{"mimeType": a.mime, "filename": a.name, "headers": [],
               "body": {"size": len(a.data), "attachmentId": f"att{gid}{n}"}} for n, a in enumerate(attachments, 1)]
    headers = [{"name": "From", "value": sender}, {"name": "To", "value": to}, {"name": "Subject", "value": subject},
               {"name": "Date", "value": "Thu, 18 Dec 2026 09:30:00 +0000"},
               {"name": "Message-ID", "value": f"<{gid}@example.com>"}]
    if references:
        headers.append({"name": "References", "value": references})
    return {"id": gid, "threadId": f"t{gid}", "labelIds": list(labels), "internalDate": str(when_ms),
            "payload": {"mimeType": "multipart/mixed", "filename": "", "headers": headers, "body": {"size": 0},
                        "parts": parts}}


def _bodies(gid: str, attachments: tuple[FakeAttachment, ...]) -> dict[str, bytes]:
    return {f"att{gid}{n}": a.data for n, a in enumerate(attachments, 1)}


_NOT_FOUND = {"error": {"code": 404, "status": "NOT_FOUND"}}


class MailboxState:
    """The fake server's own changes: each changed message's labels, the labels made since, and (task 5) the raw
    message of every mail sent and every draft saved."""

    def __init__(self) -> None:
        self.labels: dict[str, tuple[str, ...]] = {}
        self.made: list[dict[str, str]] = []
        self.sent: list[str] = []
        self.drafts: list[str] = []


_WHEN = 1_797_000_000_000   # December 2026, in Gmail's milliseconds
_NOTES = FakeAttachment("notes.txt", b"Meeting notes: bring the signed contract.", "text/plain")


@dataclass(frozen=True)
class FakeMailbox:
    messages: tuple[dict[str, Any], ...]
    attachments: Mapping[str, bytes] = field(default_factory=dict)
    state: MailboxState = field(default_factory=MailboxState, compare=False, repr=False)

    def _find(self, gid: str) -> dict[str, Any] | None:
        return next((m for m in self.messages if m["id"] == gid), None)

    def labels_of(self, gid: str) -> tuple[str, ...]:
        found = self._find(gid)
        original = tuple(found["labelIds"]) if found is not None else ()
        return self.state.labels.get(gid, original)

    def _relabel(self, gid: str, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()) -> None:
        kept = [x for x in self.labels_of(gid) if x not in remove]
        self.state.labels[gid] = (*kept, *(x for x in add if x not in kept))

    def _batch_modify(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ids = [str(i) for i in body.get("ids") or ()]
        if not ids or any(self._find(i) is None for i in ids):
            return httpx.Response(400, json={"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
        for gid in ids:
            self._relabel(gid, tuple(body.get("addLabelIds") or ()), tuple(body.get("removeLabelIds") or ()))
        return httpx.Response(204)

    def _make_label(self, request: httpx.Request) -> httpx.Response:
        label = {"id": f"Label_{len(self.state.made) + 100}", "name": str(json.loads(request.content)["name"])}
        self.state.made.append(label)
        return httpx.Response(200, json=label)

    def _outgoing(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        message = body.get("message") if request.url.path == GMAIL_DRAFTS_PATH else body
        raw = message.get("raw") if isinstance(message, dict) else None
        if not isinstance(raw, str) or not raw:
            return httpx.Response(400, json={"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
        kept = self.state.drafts if request.url.path == GMAIL_DRAFTS_PATH else self.state.sent
        kept.append(raw)
        made = {"id": f"s{len(kept)}", "threadId": str(message.get("threadId") or f"tnew{len(kept)}")}
        return httpx.Response(200, json={"id": f"d{len(kept)}", "message": made} if kept is self.state.drafts
                              else made)

    def _write(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path in (GMAIL_SEND_PATH, GMAIL_DRAFTS_PATH):
            return self._outgoing(request)
        if path == GMAIL_BATCH_MODIFY_PATH:
            return self._batch_modify(request)
        if path == GMAIL_LABELS_PATH:
            return self._make_label(request)
        gid, _, verb = path.removeprefix(GMAIL_MESSAGES_PATH + "/").partition("/")
        if self._find(gid) is None or verb not in ("trash", "untrash"):
            return httpx.Response(404, json=_NOT_FOUND)
        if verb == "trash":
            self._relabel(gid, add=("TRASH",))
        else:
            self._relabel(gid, remove=("TRASH",))
        return httpx.Response(200, json={"id": gid, "labelIds": list(self.labels_of(gid))})

    @classmethod
    def canned(cls) -> "FakeMailbox":
        """Three mails: a plain one, an HTML-only newsletter and one with a text attachment."""
        return cls((
            fake_message("m100aaa", sender="Ana López <ana@example.com>", subject="Your December invoice",
                         when_ms=_WHEN, plain="Hi,\nyour invoice for December is 42 euros.\nAna",
                         labels=("INBOX", "UNREAD", "Label_1"), references="<m099zzz@example.com>"),
            fake_message("m200bbb", sender="News <news@example.com>", subject="This week's news", when_ms=_WHEN - 60_000,
                         html="<html><head><style>p{}</style></head><body><h1>Hello</h1><p>Read &amp; enjoy.</p>"
                              "<script>alert(1)</script></body></html>"),
            fake_message("m300ccc", sender="lawyer@example.com", subject="The notes", when_ms=_WHEN - 120_000,
                         plain="Notes attached.", attachments=(_NOTES,)),
        ), _bodies("m300ccc", (_NOTES,)))

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return self._write(request)
        path = request.url.path
        if path == GMAIL_LABELS_PATH:
            return httpx.Response(200, json={"labels": [*_LABELS, *self.state.made]})
        if path == GMAIL_MESSAGES_PATH:
            limit = int(request.url.params.get("maxResults", "100"))
            shown = (m for m in self.messages if "TRASH" not in self.labels_of(m["id"]))   # Gmail lists no trash
            ordered = sorted(shown, key=lambda m: int(m["internalDate"]), reverse=True)[:limit]
            return httpx.Response(200, json={"messages": [{"id": m["id"], "threadId": m["threadId"]} for m in ordered],
                                             "resultSizeEstimate": len(ordered)})
        rest = path.removeprefix(GMAIL_MESSAGES_PATH + "/").split("/")
        found = self._find(rest[0])
        if found is None:
            return httpx.Response(404, json=_NOT_FOUND)
        if len(rest) == 1:
            return httpx.Response(200, json={**found, "labelIds": list(self.labels_of(found["id"]))})
        data = self.attachments.get(rest[-1]) if len(rest) == 3 and rest[1] == "attachments" else None
        if data is None:
            return httpx.Response(404, json=_NOT_FOUND)
        return httpx.Response(200, json={"size": len(data), "data": b64url(data)})


def is_gmail_path(path: str) -> bool:
    return path.startswith(_BASE)
