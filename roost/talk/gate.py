"""``Gate`` — the one choke point every ``ToolCallRequested`` goes through
before ``roost/talk/turn.py`` ever runs it (contract's "Talk tools + gate"
section).

Per-tool gate kinds (M1 D1/D3): a name outside the run's own allowlist, or
outside the catalog, is ``"never"``. D3's tainted-write rule: a tainted run
may create — the row is stored tainted, at most ``MAX_TAINTED_CREATES_PER_RUN``
per run — but never change or delete. D4's link guard: when a run's
``GateContext.link_guard`` is set, its ``open_page`` calls are refused
unless the url is in that ``LinkScope`` — and the verdict carries the
scope's own stored entry, which is what the browser actually opens, never
the model's spelling of it (ruling R3).

Every decision writes one encrypted ``audit`` row (``user_id``, ``bot_id``,
the tool name, the decision, its reason, the run's taint and the call's
arguments as ``audit.detail``, redacted: a write's file text, diff or note body is never kept), so the refusal path stays auditable.

Fails closed like everything else in this gate's family: a name that
isn't recognized gets ``"never"``, never a default "allow".

C3: an ``act`` tool (click, type, press_key) is judged by
``roost/computer_use/gate_rules.py:judge_act`` on the resolution the runner read
from the live page (``decide(..., act=)``), before D3's tainted-write rule: every
computer-use loop is tainted after its first look, and committing acts already
ask at the hard floor whatever the taint.

Standing permissions (docs/plans/2026-10-23-roost-full-computer.md Steps 2-3): in a routine run, ``judge_act`` may
answer ``standing_ok`` for a hard-floor act the routine's permission names; ``decide`` then has the
``StandingGuard`` re-check it live and ask the bot's own model (``roost/standing/check.py``) before the act runs, so it can only
stay ``do`` or become the hard-floor ask. The audit row carries the final reason.

Your words count (docs/plans/2026-10-23-roost-owner-words.md W2): in a run of your own chat, ``judge_act`` may answer
``owner_words`` for a send, submit, accept or delete (or typing) that quotes your own message; ``decide`` has the
``OwnerWordsGuard`` ask the bot's own model whether the words fit the act, so it stays ``do`` or becomes the hard-floor ask.

Full auto (owner, 2026-10-25): in a run of your own chat with the bot's ``auto_review`` on, ``judge_act`` may answer
``auto_review`` for a click or key on a button Roost can't read (commit class exactly ``unknown``); ``decide`` has the
``AutoReviewGuard`` read your newest request and the page title (the runner's ``review`` source) and ask the bot's own
model as the reviewer, so it stays ``do`` only on an exact ``safe`` and is otherwise the hard-floor ask.

Opening sites in your own chat (W6/W7, widened by the owner on 2026-11-03): in a run of your own 1:1 chat that can
show a card, ``open_page`` opens any address ``askable_url`` accepts, with no Open card (reason ``fresh_open``), before
D4's link guard, even after the run read pages; the runner widens the run's link scope and fence to that site. An
unsafe address is never opened. Outside your own chat D4 and the Open card are unchanged.

The create check (owner, 2026-10-29): in a run of your own chat, a tainted ``create_bot`` is judged by the approval
mode as if clean; where that is ``do`` it becomes ``checked_create``, and ``decide`` has the ``CreateCheckGuard`` read
your newest own messages (the runner's ``owner`` source) and ask the bot's own model, so it stays ``do`` only on an exact ``fits``
and is otherwise the old refusal that points to ``suggest_bot``. The created card says it was auto-checked.

Your own chat (owner, 2026-11-03, ``roost/talk/owner_chat.py``): in a run of your own chat that can show a card, a
tainted change to your records, a memory, a routine, a bot's model or the bot's own instructions (``OWNER_CHAT_TOOLS``)
is judged by the approval mode exactly as in a clean run; its ``do`` carries the reason ``owner_chat_change``. No model
check. Routines, handoffs, rooms and helpers keep D3's refusal.

The routine reviewer (smart reviewer, 2026-11-24): in a routine's own run, a tainted change to your records
(``ROUTINE_REVIEW_TOOLS``) is judged by the approval mode as in a clean run, before D3; its ``do`` becomes
``routine_review`` (Ask mode still parks, ruling Q2), and ``decide`` has the ``RoutineReviewGuard`` ask the bot's own
model whether it fits the routine's instructions and your allowances. Anything else is ``routine_skipped``: never
run, and the tool runner keeps it as a skip for you. A handoff or room run that read web content (step 5,
``GateContext.chain``) gets the same verdicts; its consent is read at the root of its chain: your own words there, or
the routine that started it. Ask me first, with no card to show there, stays ``needs_your_ok``.

The owner-chat reviewer (smart reviewer 2, step 4): in a run of your own chat that can show a card, an app, Connect
Claude Code, a connector write, a tainted ``claude_code`` and a tainted Mac write at the ``mass_edit`` floor, which
would show an Ask card today, become ``owner_chat_review`` (``roost/owner_review/rules.py``; never in Ask me first or
under your own "ask first" topic). ``decide`` has the ``OwnerReviewGuard`` ask the bot's own model whether your newest
own messages ask for the card's step: ``fits`` carries that step for the tool runner to run, anything else is the
same Ask card as today.

Private names (task 7, ``roost/privacy/exits.py``): after ``judge`` and before the model checks, a ``do`` for
``web_search``, ``fetch_text`` or ``open_page`` whose arguments (a URL's decoded path and query too) carry a hidden
private value (the chat map's people, businesses and addresses, and every listed name) is judged again: your own chat
runs it when your own newest messages name every such value, else asks (reason ``hidden_exit``, or ``needs_your_ok``
with no card); a routine or chain run goes to the routine reviewer (``routine_review``); anything else is never.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Literal, Mapping

from roost.agreed.check import AgreedFacts
from roost.agreed.constants import AGREED_REASON, AGREED_TOOLS
from roost.agreed.guard import AgreedGuard, AgreedSource
from roost.approvals import topics
from roost.approvals.models import FloorKind
from roost.approvals.floor import hard_floor
from roost.approvals.models import ApprovalState
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT, PLAN_FULL_TEXT
from roost.auto_review.constants import AUTO_REVIEW_WHY
from roost.auto_review.guard import AutoReviewGuard, ReviewSource
from roost.create_check.constants import CREATE_CHECK_MESSAGES
from roost.create_check.guard import OwnerSource
from roost.llm.types import Model
from roost.computer_use.gate_rules import judge_act, typed_chars_of
from roost.computer_use.models import ActResolution
from roost.config import Config
from roost.constants import APPROVAL_PLAN_MAX_STEPS, FRESH_RUN_OPENS_ANY_SITE, MAX_TAINTED_CREATES_PER_RUN
from roost.crypto.encryption import encrypt, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.mac.redact import redact_for_audit
from roost.owner_review.guard import OwnerReviewGuard, OwnerReviewSource
from roost.owner_review.rules import may_owner_review
from roost.owner_words.guard import OwnerWordsGuard
from roost.send_check.guard import SendCheckGuard, SendSource
from roost.privacy.constants import EXIT_TOOLS
from roost.privacy.exits import HiddenSource, carried_entries, exit_verdict
from roost.routine_review.guard import RoutineReviewGuard, RoutineSource
from roost.routine_review.rules import may_chain_review, may_routine_review, may_skip_only
from roost.standing.guard import StandingGuard, floor_ask
from roost.talk.gate_checks import GateChecks
from roost.talk.link_scope import LinkScope
from roost.talk.new_site import PAGE_OPENERS, UNSAFE_ADDRESS_TEXT, askable_url
from roost.talk.owner_chat import OWNER_CHAT_ACT_REASON, OWNER_CHAT_REASON, OWNER_CHAT_TOOLS, owner_chat_run
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_def import ToolDef
from roost.talk.verdict import TAINTED_CHANGE_TEXT, Decision, GateContext, Reason, Verdict

__all__ = [
    "Decision", "Gate", "GateContext", "LINK_REFUSAL_TEXT", "REFUSAL_TEXT", "Reason", "TAINTED_CHANGE_TEXT",
    "TAINTED_CREATE_CAP_TEXT", "Verdict", "judge",
]

logger = logging.getLogger(__name__)

REFUSAL_TEXT = "Refused: that action is not available yet."
TAINTED_CREATE_CAP_TEXT = (
    f"I read outside web content in this request, so I add at most {MAX_TAINTED_CREATES_PER_RUN} items in it. "
    "Ask me again in a new message for the rest."
)
LINK_REFUSAL_TEXT = (
    "I didn't open that link: nobody is here to OK a new site, so in this request I open only sites named or "
    "linked in your own messages, or links from a page already read for it."
)

_DETAIL_AAD = "audit:detail"

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _guard_link(arguments: Mapping[str, Any], guard: LinkScope, ctx: GateContext) -> Verdict:
    """D4/R3: allowed with the stored entry when the scope holds the link, which is what the browser opens
    (open_page is ``read``, so D3 has nothing to add). Any other address asks you once with an Open card in a
    run that can show one (owner, 2026-10-23), with the canonical address the card stores; otherwise refused."""
    matched = guard.match(str(arguments.get("url", "")))
    if matched is not None:
        return Verdict("do", "allowed", url=matched)
    offered = askable_url(arguments.get("url"))
    if offered is not None and ctx.approval is not None and ctx.approval.cards:
        return Verdict("ask", "new_site", url=offered)
    return Verdict("never", "link_not_trusted", LINK_REFUSAL_TEXT)


def _owner_opens(ctx: GateContext) -> bool:
    """Owner, 2026-11-03: a run of your own chat that can show a card opens any safe site, fresh or not."""
    return bool(FRESH_RUN_OPENS_ANY_SITE and owner_chat_run(ctx))


def _fresh_open(arguments: Mapping[str, Any]) -> Verdict:
    """Any address a card could offer opens at once, as its canonical form; anything else is never opened."""
    offered = askable_url(arguments.get("url"))
    if offered is None:
        return Verdict("never", "link_not_trusted", UNSAFE_ADDRESS_TEXT)
    return Verdict("do", "fresh_open", url=offered)


def _session_ok(arguments: Mapping[str, Any], ctx: GateContext) -> bool:
    """A Mac read skips its card only in a clean run, inside a folder with a live session OK."""
    folder = arguments.get("folder")
    return (not ctx.tainted and isinstance(folder, str) and ctx.approval is not None
            and folder.casefold() in ctx.approval.session_folders)


def _write_verdict(tool: ToolDef, name: str, arguments: Mapping[str, Any], ctx: GateContext,
                   state: ApprovalState) -> Verdict:
    """What a write does under the run's approval mode (floor, then mode, then topic switch). In a tainted run of
    your own chat, a Mac write at the ``mass_edit`` floor goes to the owner-chat reviewer instead (A2)."""
    floor = hard_floor(name, arguments, state)
    if floor == "mass_edit" and may_owner_review(name, ctx, floor=floor):
        return Verdict("do", "owner_chat_review")
    if floor is not None:
        return Verdict("ask", "hard_floor")
    if state.mode == "ask":
        return Verdict("ask", "approval_ask")
    if topics.topic_of(name) in state.ask_topics:
        return Verdict("ask", "topic_asks")
    if state.mode == "plan":
        if state.plan_steps >= APPROVAL_PLAN_MAX_STEPS:
            return Verdict("never", "plan_full", PLAN_FULL_TEXT)
        return Verdict("plan", "planned")
    if ctx.tainted and tool.kind == "write_change":
        return Verdict("do", "tainted_mac_edit")   # only a RELAX_TAINTED_TOOLS name gets this far when tainted
    return Verdict("do", "tainted_create" if ctx.tainted else "auto_edit")


def _by_approval(tool: ToolDef, name: str, arguments: Mapping[str, Any], ctx: GateContext,
                 state: ApprovalState) -> Verdict:
    if tool.kind == "read":
        if topics.topic_of(name) == "files" and not _session_ok(arguments, ctx):
            return Verdict("ask", "mac_read_asks")
        return Verdict("do", "allowed")
    return _write_verdict(tool, name, arguments, ctx, state)


def _taint_refusal(tool: ToolDef, name: str, ctx: GateContext) -> Verdict | None:
    """D3's tainted-write rule. Only a RELAX_TAINTED_TOOLS name, in Auto-edit or Plan mode, escapes a change refusal."""
    if not ctx.tainted or tool.allowed_when_tainted:
        return None
    if tool.refused_when_tainted:
        return Verdict("never", "tainted_refused", tool.tainted_refusal or TAINTED_CHANGE_TEXT)
    if tool.kind == "write_change":
        relaxed = (name in topics.RELAX_TAINTED_TOOLS and ctx.approval is not None
                   and ctx.approval.mode in ("auto_edit", "plan"))
        if not relaxed:
            return Verdict("never", "tainted_change", tool.tainted_refusal or TAINTED_CHANGE_TEXT)
    if tool.kind == "write_create" and ctx.creates >= MAX_TAINTED_CREATES_PER_RUN:
        return Verdict("never", "tainted_create_cap", TAINTED_CREATE_CAP_TEXT)
    return None


def _sandbox_verdict(tool: ToolDef, name: str, ctx: GateContext) -> Verdict:
    """Programs: a tool on the bot's own workspace runs in a clean run whatever the mode (the modes govern the
    user's things), and asks in a tainted run, since web content could be steering the code (but in your own chat,
    owner 2026-11-05, they run, unless the tool is ``sandbox_asks_when_tainted``: claude_code). The ``programs``
    topic switch makes it ask in a clean run too. Where no card can open, an ask is refused."""
    state = ctx.approval
    # owner, 2026-11-05: your own chat runs them after web content
    yours = ctx.tainted and not tool.sandbox_asks_when_tainted and owner_chat_run(ctx)
    if ctx.tainted and may_owner_review(name, ctx, floor=None):
        return Verdict("do", "owner_chat_review")   # a tainted claude_code in your own chat: the reviewer (R4.1)
    if ctx.tainted and not yours:
        verdict = Verdict("ask", "hard_floor")
    elif state is not None and topics.topic_of(name) in state.ask_topics:
        verdict = Verdict("ask", "topic_asks")
    else:
        return Verdict("do", OWNER_CHAT_ACT_REASON if yours else "allowed")
    if state is None or not state.cards:
        return Verdict("never", "needs_your_ok", NEEDS_YOUR_OK_TEXT)
    return verdict


def _always_asks(ctx: GateContext, name: str) -> Verdict:
    """An app, the Technician's connect or sign-out, a connector write: the hard floor asks in every mode, tainted or
    not; with no card to show it is never. In your own chat the owner-chat reviewer judges those it may (R4.1)."""
    floor: FloorKind = topics.FLOOR_TOOLS.get(name) or "posting"
    if may_owner_review(name, ctx, floor=floor):
        return Verdict("do", "owner_chat_review")
    return _card_or_never(ctx)


def _card_or_never(ctx: GateContext) -> Verdict:
    """The hard-floor ask, or never where no card can show."""
    if ctx.approval is None or not ctx.approval.cards:
        return Verdict("never", "needs_your_ok", NEEDS_YOUR_OK_TEXT)
    return Verdict("ask", "hard_floor")


def _own_settings_verdict(ctx: GateContext) -> Verdict:
    """Voice §4 (set_my_voice): the bot's own settings change with no card in a run of your own 1:1 chat that has
    read no outside content (clean, or site-fresh for your own new message), whatever the mode. Anywhere else (your
    chat after outside content, a routine, a handoff, a room) it is an ordinary Ask card, or never where none opens."""
    if ctx.owner_chat and (not ctx.tainted or ctx.site_fresh or owner_chat_run(ctx)):
        return Verdict("do", "allowed")   # owner, 2026-11-03: your own chat may change them after web content too
    # A routine, handoff or room never changes a bot's settings on its own, not even on a rig with no approval
    # state: with no card to show, the answer is never (needs_your_ok), as for every other hard-floor call.
    return _card_or_never(ctx)


def judge(tool: ToolDef | None, name: str, arguments: Mapping[str, Any], ctx: GateContext,
          act: ActResolution | None = None) -> Verdict:
    """The pure decision. Order: unknown / not this run's -> never; an ``act`` tool -> ``judge_act`` on the
    page's resolution (never on the arguments); a site-fresh open (W6/W7); D4's link guard; D3: a tainted run
    never changes (but for the one relaxed Mac edit) and creates at most the cap; then, when the run has an approval state, the mode's
    verdict (ask, plan or do), which only a run in the user's own chat may park."""
    if tool is None or name not in ctx.allowed:
        return Verdict("never", "not_allowed", REFUSAL_TEXT)
    if tool.kind == "act":
        return judge_act(name, act, ctx, ctx.fence, typed_chars=typed_chars_of(name, arguments))
    if name in PAGE_OPENERS and _owner_opens(ctx):   # open_page and fetch_text: one rule for a page's address
        return _fresh_open(arguments)
    if ctx.link_guard is not None and name in PAGE_OPENERS:
        return _guard_link(arguments, ctx.link_guard, ctx)
    kind = tool.kind_for(arguments)
    if kind != tool.kind:
        tool = replace(tool, kind=kind)
    if tool.asks_always and kind != "read":
        if may_skip_only(name, ctx):
            return Verdict("do", "routine_review")   # the guard keeps it as a skip with no model call (task 4)
        return _always_asks(ctx, name)
    if tool.sandbox:
        return _sandbox_verdict(tool, name, ctx)
    if tool.own_settings:
        return _own_settings_verdict(ctx)
    if name == "create_bot" and ctx.tainted and ctx.owner_chat:
        return _checked_create(tool, name, arguments, ctx)
    if ctx.tainted and name in OWNER_CHAT_TOOLS and owner_chat_run(ctx):
        return _owner_chat_change(tool, name, arguments, ctx)
    if may_routine_review(name, ctx) or may_chain_review(name, ctx):
        return _routine_review(tool, name, arguments, ctx)   # a chain: the same verdicts, consent at its root (A5)
    refused = _taint_refusal(tool, name, ctx)
    if refused is not None:
        return refused
    if ctx.approval is None or tool.no_ask:
        return Verdict("do", "tainted_create" if ctx.tainted and tool.kind == "write_create" else "allowed")
    verdict = _by_approval(tool, name, arguments, ctx, ctx.approval)
    if verdict.decision in ("ask", "plan") and not ctx.approval.cards:
        return Verdict("never", "needs_your_ok", NEEDS_YOUR_OK_TEXT)
    return verdict


def _checked_create(tool: ToolDef, name: str, arguments: Mapping[str, Any], ctx: GateContext) -> Verdict:
    """The create check: the mode's verdict as for a clean run; a ``do`` goes to the model check."""
    if ctx.approval is None:
        return Verdict("do", "checked_create")
    verdict = _write_verdict(tool, name, arguments, ctx, ctx.approval)
    if verdict.decision in ("ask", "plan") and not ctx.approval.cards:
        return Verdict("never", "needs_your_ok", NEEDS_YOUR_OK_TEXT)
    return Verdict("do", "checked_create") if verdict.decision == "do" else verdict


def _owner_chat_change(tool: ToolDef, name: str, arguments: Mapping[str, Any], ctx: GateContext) -> Verdict:
    """Your own chat: the verdict of the same call in a clean run; its ``do`` says so (``owner_chat_change``)."""
    verdict = judge(tool, name, arguments, replace(ctx, tainted=False))
    if verdict.decision != "do":
        return verdict
    agrees = name in AGREED_TOOLS and arguments.get("instructions") is not None   # work it does later by itself
    return Verdict("do", AGREED_REASON if agrees else OWNER_CHAT_REASON)


def _routine_review(tool: ToolDef, name: str, arguments: Mapping[str, Any], ctx: GateContext) -> Verdict:
    """A routine run: the verdict of the same call in a clean run; its ``do`` goes to the reviewer
    (``routine_review``), while an ask or a plan step stays (ruling Q2)."""
    verdict = judge(tool, name, arguments, replace(ctx, tainted=False))
    return Verdict("do", "routine_review") if verdict.decision == "do" else verdict


async def _hidden_exit(verdict: Verdict, name: str, arguments: Mapping[str, Any], ctx: GateContext,
                       hidden: HiddenSource | None, owner: OwnerSource | None) -> Verdict:
    """Private names (task 7): a ``do`` for a web search or page that carries a hidden private value is judged
    again by ``exit_verdict``; any other verdict, tool or run without a source is left alone."""
    if verdict.decision != "do" or name not in EXIT_TOOLS or hidden is None:
        return verdict
    carried = carried_entries(arguments, await hidden())
    return verdict if not carried else await exit_verdict(verdict, carried, ctx, owner)


class Gate:
    def __init__(self, config: Config, *, catalog: Mapping[str, ToolDef] = CATALOG,
                 standing: StandingGuard | None = None, owner_words: OwnerWordsGuard | None = None,
                 auto_review: AutoReviewGuard | None = None, create_check: Model | None = None,
                 routine_review: RoutineReviewGuard | None = None,
                 owner_review: OwnerReviewGuard | None = None, send_check: SendCheckGuard | None = None,
                 agreed: AgreedGuard | None = None) -> None:
        self._config = config
        self._catalog = MappingProxyType(dict(catalog))
        self._checks = GateChecks(config, standing=standing, owner_words=owner_words, auto_review=auto_review,
                                  create_check=create_check, routine_review=routine_review,
                                  owner_review=owner_review, send_check=send_check, agreed=agreed)

    def owner_source(self, user_id: str, thread_id: str) -> OwnerSource:
        """The create check's source for one chat: your newest own, untainted messages, read only when it runs."""
        async def read() -> tuple[str, ...]:
            from roost.computer_use.text_source import your_messages   # here: the screen loop imports this gate
            return await your_messages(self._config, user_id, thread_id, limit=CREATE_CHECK_MESSAGES)
        return read

    def agreed_source(self, user_id: str, thread_id: str, bot_id: str, arguments: Mapping[str, Any]) -> AgreedSource:
        """The agreed check's source for one call: your chat and the job it would save, read only when it runs."""
        async def read() -> AgreedFacts:
            from roost.agreed.source import agreed_facts   # here: the stores import the talk package
            return await agreed_facts(self._config, user_id, thread_id, bot_id, arguments)
        return read

    async def decide(
        self, user_id: str, bot_id: str, name: str, arguments: dict[str, Any], ctx: GateContext,
        act: ActResolution | None = None, review: ReviewSource | None = None, owner: OwnerSource | None = None,
        routine: RoutineSource | None = None, owner_review: OwnerReviewSource | None = None,
        hidden: HiddenSource | None = None, send: SendSource | None = None,
        agreed: AgreedSource | None = None,
    ) -> Verdict:
        """Decide one call and write exactly one audit row. An error while
        judging refuses; an error writing the audit row propagates, so the
        call never runs (spec §4.4: no audit row, no execution). ``act``: the
        page's resolution of a click or key (C3); an act tool without one is never.
        ``review``: where an ``auto_review`` verdict reads your request and the page title (Full auto).
        ``owner``: where a ``checked_create`` verdict reads your newest own messages.
        ``routine``: where a ``routine_review`` verdict reads the routine's words and the change's card step.
        ``owner_review``: where an ``owner_chat_review`` verdict reads your newest own messages and the card's step.
        ``hidden``: the run's private values; a ``do`` for a web search or page that carries one is checked again
        (``roost/privacy/exits.py``). ``None``: no check.
        ``send``: where a ``send_check`` verdict reads your chat and the boxes (the Send check, 2026-12-21).
        ``agreed``: where an ``agreed_work`` verdict reads your chat and the job a routine would save."""
        try:
            verdict = judge(self._catalog.get(name), name, arguments, ctx, act=act)
        except Exception:
            logger.exception("Gate failed to judge %s for bot %s", name, bot_id)
            verdict = Verdict("never", "not_allowed", REFUSAL_TEXT)
        verdict = await _hidden_exit(verdict, name, arguments, ctx, hidden, owner)
        verdict = await self._checks.route(user_id, verdict, name, arguments, ctx, act=act, review=review,
                                           owner=owner, routine=routine, owner_review=owner_review, send=send, agreed=agreed)
        await self._record_audit(user_id, bot_id, name, verdict, arguments, ctx.tainted, act, why=verdict.why)
        return verdict

    async def review_owner_step(self, user_id: str, bot_id: str, name: str, arguments: dict[str, Any],
                                ctx: GateContext, source: OwnerReviewSource | None) -> Verdict:
        """A step that would park its own Ask card (``upload_picture``, owner 2026-12-06): in your own chat, where the
        owner-chat reviewer may judge it, a ``do`` carrying the step when your words fit; anything else is the card
        (or never where none can show). One audit row, as ``decide`` writes."""
        verdict = Verdict("do", "owner_chat_review") if may_owner_review(name, ctx, floor=None) else floor_ask(ctx)
        verdict = await self._checks.route(user_id, verdict, name, arguments, ctx, owner_review=source)
        await self._record_audit(user_id, bot_id, name, verdict, arguments, ctx.tainted)
        return verdict

    async def record_approved(
        self, user_id: str, bot_id: str, name: str, arguments: dict[str, Any], *,
        reason: Literal["approved", "plan_accepted", "skip_done"], tainted: bool,
        act: ActResolution | None = None,
    ) -> None:
        """The audit row for a call the user approved (a card's Yes, an accepted plan, or Do it on a routine skip):
        decision ``do``."""
        await self._record_audit(user_id, bot_id, name, Verdict("do", reason), arguments, tainted, act)

    async def record_refused(
        self, user_id: str, bot_id: str, name: str, arguments: dict[str, Any], *, tainted: bool,
        act: ActResolution | None = None, refused: str = "",
    ) -> None:
        """The audit row for an act the screen loop refused before the gate judged it: decision ``never``.
        ``refused`` is the fixed key of the loop's refusal (``roost/computer_use/refusal_keys.py``), kept in the
        row's detail so the logs say why."""
        await self._record_audit(user_id, bot_id, name, Verdict("never", "loop_refused"), arguments, tainted, act,
                                 refused=refused)

    async def check(
        self, user_id: str, bot_id: str, name: str, arguments: dict[str, Any], *, allowed: frozenset[str] | None = None,
    ) -> Decision:
        """Decision-only shortcut for a clean run (tests, simple callers);
        ``allowed`` defaults to the whole catalog, the old global bound."""
        ctx = GateContext(allowed=frozenset(self._catalog) if allowed is None else allowed)
        return (await self.decide(user_id, bot_id, name, arguments, ctx)).decision

    async def _record_audit(
        self, user_id: str, bot_id: str, action: str, verdict: Verdict, arguments: dict[str, Any], tainted: bool,
        act: ActResolution | None = None, *, refused: str = "", why: str = "",
    ) -> None:
        """``why``: the fixed key of a refused auto-review (``AUTO_REVIEW_WHY``); anything else is never written."""
        dek = await get_user_dek(self._config, user_id)
        redacted = redact_for_audit(action, arguments, dek, act=act)
        if refused:
            redacted = {**redacted, "refused": refused}
        if why in AUTO_REVIEW_WHY:
            redacted = {**redacted, "why": why}
        detail = encrypt(json.dumps(redacted), dek, user_aad(user_id, _DETAIL_AAD))
        async with db_session(self._config) as db:
            await db.execute(
                "INSERT INTO audit (user_id, bot_id, action, decision, detail, created_at, reason, tainted) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (user_id, bot_id, action, verdict.decision, detail, _now_iso(), verdict.reason, int(tainted)),
            )
            await db.commit()
