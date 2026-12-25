"""Which acts the routine reviewer judges (step 3, R3.1; pure): in a routine's own run, a send, post, submit or
accept click or key on a plain control, which would otherwise park on an Ask card that waits for the next run.

A click on a button Roost can't read is reviewed too (``press``; owner, 2026-12-24: every card that expired from
2026-12-21 on was one, and nobody watches a routine), with a stricter question, unless the button has no name, shows a
price, or its name, icon or dialog speaks of money, deleting, an account or a call (``careful_words``).

The action is read from the page's resolution (``standing.matching.act_action`` and the commit class), never from
the model's arguments. Paying, deleting and account changes have no action here, so they never reach
a reviewer; nor does a covered control, a refusal, a consent box, a cross-origin frame, a password or file box, a text
flag or a screen act (``auto_review.rules.plain_control``). Ask me first and the Browsing actions topic keep
the card (A1); ``ROOST_ROUTINE_REVIEWER=off`` keeps it too (A9)."""

from __future__ import annotations

from roost.approvals.models import FloorKind, PendingCall
from roost.auto_review.rules import BROWSING_TOPIC, class_of, plain_control
from roost.computer_use.careful_words import needs_your_card
from roost.computer_use.commit_words import shown_words
from roost.computer_use.models import ActResolution, resolution_from_json
from roost.purchases.rules import UNREAD_CLASS, is_purchase
from roost.routine_review.rules import routine_reviewer_on
from roost.standing.matching import act_action
from roost.talk.run_kinds import routine_run
from roost.talk.verdict import GateContext

PRESS = "press"        # a click on a button Roost can't read
REVIEWED_ACTIONS: frozenset[str] = frozenset({"send", "post", "submit", "accept", PRESS})
_ACCEPT = "accept"
_ASK_MODE = "ask"


def _presses(r: ActResolution) -> bool:
    target = r.target
    return (target is not None and r.tool == "click" and class_of(r) == UNREAD_CLASS and bool(shown_words(target))
            and not is_purchase(r) and not needs_your_card(target))


def act_kind(r: ActResolution) -> str | None:
    """``post``, ``send`` or ``submit`` as a standing permission reads it; ``accept`` for an accept; ``press`` for a
    button Roost can't read that may be reviewed; else None."""
    action = act_action(r)
    if action is not None:
        return action
    if _presses(r):
        return PRESS
    return _ACCEPT if r.target is not None and r.tool != "type" and class_of(r) == _ACCEPT else None


def may_routine_act(ctx: GateContext, r: ActResolution, kind: FloorKind) -> bool:
    """True when the routine reviewer may stand in for the parked card at floor ``kind`` (its model still decides)."""
    state = ctx.approval
    if state is None or not routine_run(ctx) or not routine_reviewer_on():
        return False
    if kind != "commit_click" or r.space != "page" or act_kind(r) not in REVIEWED_ACTIONS:
        return False
    if r.target is not None and (r.target.form_has_card or r.target.money == "card"):   # defensive: it pays
        return False
    return plain_control(r) and state.mode != _ASK_MODE and BROWSING_TOPIC not in state.ask_topics


def act_kind_of(step: PendingCall) -> str | None:
    """A kept act's reviewed action from its frozen resolution; None for a record step or one that can't be read."""
    if step.act is None:
        return None
    try:
        return act_kind(resolution_from_json(step.act))
    except (ValueError, TypeError):
        return None
