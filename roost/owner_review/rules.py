"""Which calls the owner-chat reviewer judges (ruling R4.1, A1, A2).

In a 1:1 run of your own chat that can show a card: ``install_app``, ``remove_app``, ``connect_claude_code``,
``claude_code`` in a run that read outside content, and a Mac write in a tainted run at the ``mass_edit`` floor (the
only Mac write that asks there today). Never in Ask me first or Show me a plan, and never when you set the tool's topic
to ask first (``programs`` for apps and Claude Code, ``files`` for the Mac). Everything else keeps today's card:
a ``use_connector`` write (it may pay or move money, and paying always asks you), ``sign_out_claude_code``,
``use_vault_password``, ``use_certificate`` (it always asks), a secret, a Mac read, rename or trash, paying. ``ROOST_OWNER_CHAT_REVIEWER=off`` turns it off.

``upload_picture`` (owner, 2026-12-06): your chat's photos into a page's file box; the browsing "ask first" switch
keeps its card. ``upload_file`` (2026-12-19): a file of the chat's list into a page's file box, the same way.

``mail_send`` (Google mail, task 5): sending mail, clean or tainted, judged on the Send card's rows (From, To, Cc,
Subject, Message); the ``mail`` "ask first" switch keeps its card.

``fetch_file`` (get it and send it to me, 2026-12-19): a file from a link into your chat, judged on its card's rows
(Site, Link, Name); the ``files`` "ask first" switch keeps its card."""

from __future__ import annotations

import os
from types import MappingProxyType
from typing import Mapping

from roost.approvals.models import FloorKind
from roost.owner_review.constants import OWNER_REVIEWER_ENV, OWNER_REVIEWER_OFF
from roost.talk.owner_chat import owner_chat_run
from roost.talk.verdict import GateContext

_MAC_TOOLS: frozenset[str] = frozenset({"mac_write_new", "mac_edit"})
_CLAUDE_CODE = "claude_code"
_MAIL_SEND = "mail_send"     # Google mail (task 5): sending mail you asked for, judged on the Send card's rows
_FETCH_FILE = "fetch_file"   # a file from a link you asked for

OWNER_REVIEW_TOOLS: frozenset[str] = frozenset({
    "install_app", "remove_app", "connect_claude_code", _CLAUDE_CODE, *_MAC_TOOLS, "upload_picture", "upload_file", _MAIL_SEND, _FETCH_FILE,
})
# install_app / remove_app, connect_claude_code, a tainted claude_code (no floor), the Mac's big edit.
# "posting" is mail_send's alone (a connector write keeps its card: it may pay).
OWNER_REVIEW_FLOORS: frozenset[FloorKind | None] = frozenset({"install_app", "claude_code", "mass_edit", "posting",
                                                              "download", None})

# A1: the topic whose "ask first" switch keeps the card.
_TOPIC_OF: Mapping[str, str] = MappingProxyType({
    "install_app": "programs", "remove_app": "programs", "connect_claude_code": "programs", _CLAUDE_CODE: "programs",
    "mac_write_new": "files", "mac_edit": "files", "upload_picture": "browsing", "upload_file": "browsing",
    _MAIL_SEND: "mail",
    _FETCH_FILE: "files",
})


def owner_reviewer_on() -> bool:
    return os.environ.get(OWNER_REVIEWER_ENV, "on") != OWNER_REVIEWER_OFF


# Ask me first and Show me a plan keep every card (A1; the coordinator's ruling of 2026-11-25 for ``plan``).
_CARD_MODES: frozenset[str] = frozenset({"ask", "plan"})


def asks_first(name: str, ctx: GateContext) -> bool:
    """Ask me first, Show me a plan, or your own "ask first" switch for this tool's topic: the card stays (A1)."""
    state = ctx.approval
    if state is None or state.mode in _CARD_MODES:
        return True
    topic = _TOPIC_OF.get(name)
    return topic is not None and topic in state.ask_topics


def _in_scope(name: str, ctx: GateContext, floor: FloorKind | None) -> bool:
    if name == _CLAUDE_CODE and not ctx.tainted:
        return False                    # a clean claude_code already runs with no card
    if name in _MAC_TOOLS:
        return ctx.tainted and floor == "mass_edit"   # A2: only the big edit asks in a tainted run of your chat
    if floor == "posting":
        return name == _MAIL_SEND                     # never a connector write (paying always asks you)
    return True


def may_owner_review(name: str, ctx: GateContext, *, floor: FloorKind | None) -> bool:
    """This call, which would show an Ask card today, goes to the owner-chat reviewer instead."""
    return (owner_chat_run(ctx) and owner_reviewer_on() and name in OWNER_REVIEW_TOOLS
            and floor in OWNER_REVIEW_FLOORS and not asks_first(name, ctx) and _in_scope(name, ctx, floor))
