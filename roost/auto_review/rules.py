"""Which acts a reviewer may judge instead of an Ask card (pure).

Only in Full auto (the bot's ``auto_review`` on and its Browsing actions not set to ask) or, for a button Roost can't
read and whatever that switch says (buy on your word, 2026-12-10), in your own chat with the bot on Just do it
(``auto_edit``); only in a run that may show
cards and is no routine run, only a click or key on the page whose floor is ``commit_click`` and whose commit class
is ``unknown``, or (owner, 2026-11-05) ``send``, ``submit`` or ``accept``, which the reviewer checks against what you
asked; a send of text the bot wrote itself keeps its Send card. Never a covered control, a refusal, a consent box, a
cross-origin frame, a password or file box, a control beside card money (card boxes in its form, or a payment
frame), typed text, or anything outside Brave. Paying, deleting, account changes
and every other floor keep their card."""

from __future__ import annotations

from roost.approvals.models import FloorKind
from roost.auto_review.constants import AUTO_REVIEW_ASKED_CLASSES, AUTO_REVIEW_CLASS, AUTO_REVIEW_TOOLS, WHY_NOT_PLAIN
from roost.computer_use.commit_words import commit_class
from roost.computer_use.models import ActResolution
from roost.talk.owner_chat import owner_chat_run
from roost.talk.verdict import GateContext

BROWSING_TOPIC = "browsing"
FILE_INPUT = "file"
CARD_MONEY = "card"
OWNER_CHAT_REVIEW_MODE = "auto_edit"    # Just do it: Ask me first and Show me a plan keep every card


def _cards_run(ctx: GateContext) -> bool:
    """A run that may show cards, is no routine run, and whose Browsing actions are not set to ask."""
    state = ctx.approval
    return (state is not None and state.cards and state.standing is None
            and BROWSING_TOPIC not in state.ask_topics)


def _full_auto(ctx: GateContext) -> bool:
    """The bot's own switch, in any mode (as before)."""
    return _cards_run(ctx) and ctx.approval is not None and ctx.approval.auto_review


def _own_chat_review(ctx: GateContext) -> bool:
    """Buy on your word (2026-12-10): your own chat on Just do it, whatever the bot's switch says."""
    return (_cards_run(ctx) and owner_chat_run(ctx) and ctx.approval is not None
            and ctx.approval.mode == OWNER_CHAT_REVIEW_MODE)


def plain_control(r: ActResolution) -> bool:
    target = r.target
    if target is None or r.covered_by or r.refusal or r.space != "page" or r.text_flags:
        return False
    if target.money == CARD_MONEY or target.form_has_card:
        return False                    # card money never goes to a reviewer: its card asks, switch on or off
    return not (target.in_consent or target.cross_origin_frame or target.secret_field
                or target.input_type == FILE_INPUT)


def class_of(r: ActResolution) -> str:
    """A click is read again from its own control, as ``act_commits`` does; a key keeps its resolved class."""
    return commit_class(r.target) if r.tool == "click" and r.target is not None else r.commit


def _reviewable(ctx: GateContext, r: ActResolution, kind: FloorKind) -> bool:
    """Everything but the control's plainness: the floor, the tool, the run and the commit class. A button Roost
    can't read is reviewed in Full auto or in your own chat on Just do it; a send, submit or accept only in Full auto."""
    if kind != "commit_click" or r.tool not in AUTO_REVIEW_TOOLS:
        return False
    commit = class_of(r)
    if commit == AUTO_REVIEW_CLASS:
        return _full_auto(ctx) or _own_chat_review(ctx)
    return commit in AUTO_REVIEW_ASKED_CLASSES and not r.own_text and _full_auto(ctx)


def may_auto_review(ctx: GateContext, r: ActResolution, kind: FloorKind) -> bool:
    """True when a reviewer may stand in for the card at floor ``kind`` (the model check still decides)."""
    return _reviewable(ctx, r, kind) and plain_control(r)


def unreviewed_why(ctx: GateContext, r: ActResolution, kind: FloorKind) -> str:
    """``not_plain`` when a reviewer would have judged this act but its control is one it never judges; else ""."""
    return WHY_NOT_PLAIN if _reviewable(ctx, r, kind) and not plain_control(r) else ""
