"""``ApprovedCalls``: runs the one stored step of a card after the user's Yes.

It runs EXACTLY what the card stored (never anything the bot says afterwards), audits it (decision
``do``, reason ``approved``, ``plan_accepted`` or ``skip_done``) before it runs, and returns the outcome. A Mac step
re-checks its file hash, its grant and its bot inside the Mac handler's ``execute``.

A routine skip (smart reviewer, ruling Q5) arrives as a card with ``from_skip``: only the reason ``skip_done`` runs
it, and that reason is the one way its tainted ``write_change`` runs; ``skip_done`` on any other card runs nothing.
A skipped click or key (step 3) re-runs through ``ScreenReruns`` with that reason: the same control on a fresh
resolution, audited ``skip_done``."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from roost.approvals import topics
from roost.approvals.models import ApprovalCard, PendingCall, StepOutcome
from roost.approvals.web_reads import WEB_READ_TOOLS
from roost.privacy.constants import SKIP_WEB_READ_TEXT
from roost.choices.models import CHOICE_TOOL
from roost.constants import CU_ACT_TOOLS, CU_CARD_RERUN_TOOLS
from roost.events.hub import EventHub
from roost.talk.domain_tools import DomainTools, RecordContext
from roost.talk.gate import TAINTED_CHANGE_TEXT, Gate
from roost.talk.new_site import open_card_host
from roost.talk.owner_chat import OWNER_CHAT_OWN_TOOLS, OWNER_CHAT_TOOLS
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG

if TYPE_CHECKING:
    from roost.approvals.web_reads import WebReads
    from roost.computer_use.reruns import ScreenReruns
    from roost.talk.new_site import PageOpens

logger = logging.getLogger(__name__)

_DIDNT_RUN = "It didn't run. Nothing changed."
FLOOR_IN_PLAN_TEXT = "This step needs its own question, so a plan can't run it."
ApprovedReason = Literal["approved", "plan_accepted", "skip_done"]
# Your own chat (owner, 2026-11-03): the gate parks such a tainted change only there, so your Yes runs it.
# ``create_bot``: the gate parks a tainted one only in your own chat, and your Yes is its create check.
_RELAXED_WHEN_TAINTED = (topics.RELAX_TAINTED_TOOLS | topics.ASK_WHEN_TAINTED_TOOLS | OWNER_CHAT_TOOLS
                         | frozenset({"create_bot"}))


def _tainted_refused(card: ApprovalCard, step: PendingCall, reason: ApprovedReason) -> bool:
    """D3 at the Yes: a tainted card's ``write_change`` runs only for a relaxed tool; a skip's only by ``skip_done``."""
    if card.from_skip:
        return reason != "skip_done"
    if not card.tainted or CATALOG[step.tool].kind_for(step.arguments) != "write_change":
        return False
    return step.tool not in _RELAXED_WHEN_TAINTED


def _never_runs(card: ApprovalCard, step: PendingCall, reason: ApprovedReason) -> bool:
    """An options card is answered, never run; ``skip_done`` runs only a skip, and a skip runs only by ``skip_done``:
    its record change, or its click or key re-run on the same control (step 3). An Open-card step never runs from a
    skip (a new site is never reviewed, so none is ever kept), except a page that carries a private name, which the
    reviewer judged and kept (private names, task 7)."""
    if step.tool == CHOICE_TOOL or (reason == "skip_done" and not card.from_skip):
        return True
    if not card.from_skip:
        return False
    is_act = step.tool in CU_ACT_TOOLS or step.act is not None
    opens = open_card_host(step) is not None and not step.private_exit   # a private-name page: kept as a skip (task 7)
    return opens or (is_act and reason != "skip_done")   # a record: _tainted_refused


class ApprovedCalls:
    def __init__(self, domain: DomainTools, gate: Gate, talk: TalkStore, events: EventHub,
                 *, screen: "ScreenReruns | None" = None, pages: "PageOpens | None" = None,
                 web: "WebReads | None" = None) -> None:
        self._screen = screen     # C3: approved clicks and keys; None: such a step never runs
        self._pages = pages       # Open cards: an approved new site; None: such a step never runs
        self._web = web           # a web search or page read that carried a private name; None: never runs
        self._domain = domain
        self._gate = gate
        self._talk = talk
        self._events = events

    async def run(self, user_id: str, card: ApprovalCard, step: PendingCall, *,
                  reason: ApprovedReason = "approved") -> StepOutcome:
        """Run one stored step. The rules the gate applies to a run still hold: a card from a tainted run
        never changes anything but the one relaxed Mac edit, and a step that hits the hard floor needs a card
        of its own, never a plan. A card from a tainted run changes nothing but the relaxed Mac edit, the asking
        tools and what your own chat may change (``OWNER_CHAT_TOOLS``: only your own chat parks one)."""
        if _never_runs(card, step, reason):
            return StepOutcome(False, _DIDNT_RUN)
        if step.tool in CU_ACT_TOOLS or step.act is not None:
            return await self._screen_step(user_id, card, step, reason)
        if open_card_host(step) is not None:
            return await self._open_step(user_id, card, step, reason)
        if step.private_exit and step.tool in WEB_READ_TOOLS:
            return await self._web_step(user_id, card, step, reason)
        if not self._domain.handles(step.tool) or step.tool not in CATALOG:
            return StepOutcome(False, _DIDNT_RUN)
        if _tainted_refused(card, step, reason):
            return StepOutcome(False, TAINTED_CHANGE_TEXT)
        if reason == "plan_accepted" and step.floor is not None:
            return StepOutcome(False, FLOOR_IN_PLAN_TEXT)
        await self._gate.record_approved(
            user_id, card.bot_id, step.tool, dict(step.arguments), reason=reason, tainted=card.tainted)
        clean = step.tool in OWNER_CHAT_OWN_TOOLS     # the bot's own things run clean after your Yes, as in your chat
        ctx = RecordContext(user_id=user_id, bot_id=card.bot_id, tainted=card.tainted and not clean,
                            thread_id=card.thread_id)
        try:
            outcome = await self._domain.execute(step.tool, dict(step.arguments), ctx)
        except Exception as exc:
            # The type name only: an error from a file step must never put a path or text in a log.
            logger.warning("An approved %s step of bot %s failed: %s", step.tool, card.bot_id, type(exc).__name__)
            return StepOutcome(False, _DIDNT_RUN)
        return StepOutcome(not outcome.failed, outcome.text, outcome.tainted)

    async def _open_step(self, user_id: str, card: ApprovalCard, step: PendingCall,
                         reason: ApprovedReason) -> StepOutcome:
        """An Open card: the bot's browser opens exactly the stored address. A plan never carries one."""
        if reason == "plan_accepted":
            return StepOutcome(False, FLOOR_IN_PLAN_TEXT)
        if self._pages is None:
            return StepOutcome(False, _DIDNT_RUN)
        await self._gate.record_approved(
            user_id, card.bot_id, step.tool, dict(step.arguments), reason=reason, tainted=card.tainted)
        return await self._pages.open(user_id, card, step)

    async def _web_step(self, user_id: str, card: ApprovalCard, step: PendingCall,
                        reason: ApprovedReason) -> StepOutcome:
        """Private names (task 7): the stored web search or page read, through the bot's own browser. A kept skip's
        never runs: its text would reach no run, only your screen, so Do it answers a fixed sentence."""
        if reason == "plan_accepted":
            return StepOutcome(False, FLOOR_IN_PLAN_TEXT)
        if reason == "skip_done" or card.from_skip:
            return StepOutcome(False, SKIP_WEB_READ_TEXT)
        if self._web is None:
            return StepOutcome(False, _DIDNT_RUN)
        await self._gate.record_approved(
            user_id, card.bot_id, step.tool, dict(step.arguments), reason=reason, tainted=card.tainted)
        return await self._web.run(user_id, card.bot_id, step)

    async def _screen_step(self, user_id: str, card: ApprovalCard, step: PendingCall,
                           reason: ApprovedReason) -> StepOutcome:
        """C3: a click, typing or key press resolves the page again and acts only on the same control
        (``ComputerUse.rerun``, which writes the audit row with ``reason``). A plan never carries one: it asks on its
        own."""
        if reason == "plan_accepted":
            return StepOutcome(False, FLOOR_IN_PLAN_TEXT)
        if self._screen is None or step.tool not in CU_CARD_RERUN_TOOLS or step.act is None:
            return StepOutcome(False, _DIDNT_RUN)
        try:
            return await self._screen.rerun(user_id, card, step, reason=reason)
        except Exception as exc:
            logger.warning("An approved %s step of bot %s failed: %s", step.tool, card.bot_id, type(exc).__name__)
            return StepOutcome(False, _DIDNT_RUN)
