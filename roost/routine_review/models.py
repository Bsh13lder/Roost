"""The reviewer's records: ``RoutineSkip`` (a call the reviewer did not run, waiting for you) and ``Allowance``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from roost.approvals.models import ApprovalCard, CardState, PendingCall, RowOut

SkipState = Literal["open", "done", "failed", "dismissed"]
SkipSource = Literal["routine", "handoff", "room"]
ConsentKind = Literal["routine", "owner"]   # what a review's consent is: a routine's page, or your own words (step 5)
SKIP_TAINTED = True   # every skip comes from a tainted run (only those reach the reviewer)
ROUTINE_SOURCE: SkipSource = "routine"


@dataclass(frozen=True)
class RoutineSkip:
    id: str
    user_id: str
    bot_id: str
    routine_id: str | None         # None: a handoff or room chain rooted in your own words
    run_id: str
    thread_id: str
    tool: str
    state: SkipState
    step: PendingCall
    created_at: str
    closed_at: str | None
    source: SkipSource = ROUTINE_SOURCE
    chat_thread_id: str | None = None   # where a chain skip's line is posted (A4)
    act_host: str | None = None         # an act skip's host


@dataclass(frozen=True)
class Allowance:
    id: str
    user_id: str
    bot_id: str
    routine_id: str
    tool: str
    words: str
    created_at: str
    revoked_at: str | None
    host: str | None = None    # None for a record tool; the act's host for "act:<action>"


class SkipOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    bot_id: str
    routine_id: str | None
    source: SkipSource
    run_id: str
    thread_id: str
    chat_thread_id: str | None
    state: SkipState
    title: str
    rows: list[RowOut]
    created_at: str
    may_allow: bool                   # Always for this routine: only a routine's own skip (A6) that can run
    can_do: bool = True               # False: Do it and Always can't run it (e.g. a Send with text no card showed)
    tainted: bool = SKIP_TAINTED      # its title and rows are the bot's words from a run that read outside content


class AllowanceOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    routine_id: str
    words: str
    created_at: str


def skip_as_card(skip: RoutineSkip) -> ApprovalCard:
    """The skip as an ``ApprovalCard`` so the existing executor and previews can run and show its stored step."""
    return ApprovalCard(
        id=skip.id, user_id=skip.user_id, bot_id=skip.bot_id, thread_id=skip.thread_id, work_item_id=None,
        kind="ask", state=CardState.OPEN, steps=(skip.step,), request="", tainted=True, session_offer=False,
        answer_item_id=None, created_at=skip.created_at, closed_at=skip.closed_at, from_skip=True)


def may_allow(skip: RoutineSkip) -> bool:
    """Always for this routine is offered only on a routine's own skip (A6, R5.1), and on an act only with the site
    its allowance would name. Never on Trash, Send or Share: they are always skips with no consent read, so an
    allowance would promise what it can't keep; nor on a button Roost can't read: "press anything there" is no
    allowance."""
    from roost.routine_review.rules import ROUTINE_SKIP_ONLY_TOOLS   # here: the rules build on the talk modules
    from roost.routine_review.act_rules import PRESS, act_kind_of
    if skip.source != ROUTINE_SOURCE or skip.routine_id is None or skip.tool in ROUTINE_SKIP_ONLY_TOOLS:
        return False
    return skip.step.act is None or (
        bool(skip.act_host) and not _money_step(skip.step) and act_kind_of(skip.step) != PRESS)


def _money_step(step: PendingCall) -> bool:
    """M2 (2026-11-27): an act that pays or shows money (a currency amount, card boxes, a paying word) is never
    allowed for good; Do it runs it once. Paying never reaches the reviewer, so this is defensive."""
    from roost.computer_use.commit_words import commit_class   # here: the screen modules build on approvals
    from roost.computer_use.models import resolution_from_json
    try:
        act = resolution_from_json(step.act or {})
    except ValueError:
        return True
    target = act.target
    if target is None:
        return False
    found = commit_class(target) if act.tool == "click" else act.commit
    return target.money in ("currency", "card") or found == "spend"


def skip_out(skip: RoutineSkip) -> SkipOut:
    from roost.routine_review.service import runnable   # here: the service builds on this module
    can_do = runnable(skip)
    rows = [RowOut(key=r.key, label=r.label, value=r.value, truncated=False) for r in skip.step.rows]
    return SkipOut(id=skip.id, bot_id=skip.bot_id, routine_id=skip.routine_id, source=skip.source,
                   run_id=skip.run_id, thread_id=skip.thread_id, chat_thread_id=skip.chat_thread_id,
                   state=skip.state, title=skip.step.title, rows=rows, created_at=skip.created_at,
                   may_allow=may_allow(skip) and can_do, can_do=can_do)


def allowance_out(allowance: Allowance) -> AllowanceOut:
    return AllowanceOut(id=allowance.id, routine_id=allowance.routine_id, words=allowance.words,
                        created_at=allowance.created_at)
