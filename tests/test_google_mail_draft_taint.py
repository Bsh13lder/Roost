"""A draft after outside content (final review, Important 3): a routine, handoff or room run that read a mail never
stages a draft (it could carry other mail's words to any address); a tainted run of your own chat drafts by the
approval mode, exactly as a clean one."""

from __future__ import annotations

from roost.approvals.models import ApprovalState
from roost.google.tool_specs import TAINTED_MAIL_DRAFT_TEXT
from roost.routine_review.rules import ROUTINE_REVIEW_TOOLS
from roost.standing.models import StandingState
from roost.talk.gate import GateContext, judge
from roost.talk.owner_chat import OWNER_CHAT_REASON, OWNER_CHAT_TOOLS
from roost.talk.tool_catalog import CATALOG
from roost.talk.verdict import Verdict

ARGS = {"to": ["ana@example.com"], "subject": "Lunch", "text": "See you."}


def _ctx(mode: str = "auto_edit", *, routine: bool = False, **over) -> GateContext:
    standing = (StandingState(routine_id="r1", instructions="x", permissions=(), today="2026-12-18")
                if routine else None)
    fields: dict[str, object] = dict(allowed=frozenset(CATALOG), tainted=True, owner_chat=True,
                                     approval=ApprovalState(mode=mode, ask_topics=frozenset(), cards=True,
                                                            standing=standing))
    fields.update(over)
    return GateContext(**fields)  # type: ignore[arg-type]


def _draft(ctx: GateContext) -> Verdict:
    return judge(CATALOG["mail_draft"], "mail_draft", ARGS, ctx)


def test_a_tainted_routine_handoff_or_room_never_drafts():
    refused = Verdict("never", "tainted_refused", TAINTED_MAIL_DRAFT_TEXT)
    assert _draft(_ctx(routine=True, owner_chat=False)) == refused
    assert _draft(_ctx(owner_chat=False, chain=True)) == refused
    assert TAINTED_MAIL_DRAFT_TEXT.startswith("Refused") and "draft" in TAINTED_MAIL_DRAFT_TEXT
    assert "mail_draft" not in ROUTINE_REVIEW_TOOLS        # never the routine reviewer: plainly refused


def test_a_tainted_own_chat_drafts_by_the_mode():
    assert "mail_draft" in OWNER_CHAT_TOOLS
    assert _draft(_ctx()) == Verdict("do", OWNER_CHAT_REASON)
    assert _draft(_ctx("ask")).decision == "ask"
    assert _draft(_ctx("plan")).decision == "plan"


def test_a_clean_routine_still_drafts():
    assert _draft(_ctx(routine=True, owner_chat=False, tainted=False)).decision == "do"
