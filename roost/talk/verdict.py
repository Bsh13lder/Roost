"""The gate's verdict and the run context it judges by.

Kept apart from ``roost/talk/gate.py`` so the computer-use rules (``roost/computer_use/gate_rules.py``) can
build verdicts without importing the gate that calls them. ``roost.talk.gate`` re-exports every name here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from roost.approvals.models import ApprovalState, PendingCall
from roost.computer_use.fence import SiteFence
from roost.llm.types import PrivacyScope
from roost.standing.models import StandingMatch
from roost.talk.link_scope import LinkScope


# D3: outside your own chat (a routine, a handoff, a room, a helper) a run that read outside content changes
# nothing; in your own chat the same change just runs (roost/talk/owner_chat.py), so that is where to ask.
TAINTED_CHANGE_TEXT = (
    "Not changed: this task read outside web content and nobody is here to ask, so I don't change or delete "
    "your data from it. Ask me in our own chat and I'll do it."
)

Decision = Literal["do", "never", "ask", "plan"]
Reason = Literal[
    "allowed", "tainted_create", "not_allowed", "link_not_trusted", "tainted_change", "tainted_create_cap",
    "tainted_refused", "approval_ask", "topic_asks", "hard_floor", "mac_read_asks", "planned", "auto_edit",
    "tainted_mac_edit", "needs_your_ok", "plan_full", "approved", "plan_accepted",
    "act_refused", "new_site",   # C3: a click or key the page side refuses; a link or form to a host off the fence
    "loop_refused",              # C3: the screen loop refused an act before the gate judged it (busy, look first…)
    "standing_ok",               # a routine's standing permission covers this hard-floor act (and the bot's model said fits)
    "owner_words",               # W2: your own message asked for this hard-floor act (and the bot's model said fits)
    "fresh_open",                # your own chat opens an address you didn't name (W6/W7, 2026-11-03)
    "owner_site",                # your own chat: a click or key goes to another site (the fence widens to it)
    "auto_review",               # Full auto: a button Roost can't read, in your own chat (and the bot's model said safe)
    "checked_create",            # a tainted create_bot in your own chat (and the bot's model said it fits your words)
    "owner_chat_change",         # a tainted change your own chat asked for: records, memories, routines, settings
    "agreed_work",               # ...a routine's instructions (and the bot's model said you agreed; roost/agreed/)
    "agreed_unsure",             # ...and it did not: not saved, the bot uses its proposal card
    "owner_chat_act",            # your own chat: only paying asks (2026-11-05): sends, forms, your details, programs
    "send_check",                # your own chat: the bot's own text sent only on your words (2026-12-21, roost/send_check/)
    "routine_review",            # a tainted record change in a routine run (and the bot's model said it fits the routine)
    "routine_skipped",           # ...and it did not: never run, kept as a skip for the owner (smart reviewer)
    "skip_done",                 # the owner's Do it (or Always) on that skip ran its stored call
    "owner_chat_review",         # your own chat: an app, Claude Code, a connector write or a big Mac edit you asked for
    "buy_on_word",               # your own chat: a purchase at or under your spend limit (and the bot's model said
                                 # your words ask for it)
    "purchase_allowed",          # your own chat: a purchase your Allow on a Purchase card still covers on that site
    "hidden_exit",               # a web search or page that would carry a private name out (roost/privacy/exits.py)
]


@dataclass(frozen=True)
class GateContext:
    allowed: frozenset[str]
    tainted: bool = False
    creates: int = 0
    link_guard: LinkScope | None = None   # None: no link limit for this run
    approval: ApprovalState | None = None  # None: today's verdicts (every old rig)
    fence: SiteFence | None = None         # C3: the run's site fence; None: no Linux computer (acts are never)
    owner_chat: bool = False               # W6: a 1:1 run made only of your own messages (no routine, handoff, room)
    site_fresh: bool = False               # W7: that run has read no new outside content yet (opening sites only)
    check_model: str | None = None         # the bot's own model: a check that needs a model's judgement runs on it
    chain: bool = False                    # a run made of handoff items, or a room run (step 5: consent at the root)
    privacy: PrivacyScope | None = None    # whose listed names a model check hides (set by ``GateChecks``)


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: Reason
    text: str | None = None
    url: str | None = None   # R3: the scope entry a guarded open_page opens instead of the model's string
    standing: StandingMatch | None = None   # standing_ok: the permission the gate re-checks and the model check judges
    step: PendingCall | None = None   # routine_skipped: the step kept as a skip; owner_chat_review: the one step to run
    # routine_review of a web search or page (private names): the private entries it carries, each its spellings
    carried: tuple[tuple[str, ...], ...] = ()
    # a hard-floor ask that came from a refused auto-review: its fixed key (``AUTO_REVIEW_WHY``), kept in the audit row
    why: str = ""
