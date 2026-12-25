"""``RoutineReviewGuard``: what the gate does with a ``routine_review`` verdict before the change or act runs.

The pure judge only saw a tainted change to the owner's records, or a send, post, submit or accept click (step 3), in
a routine run, in a mode where it would run. The guard reads the routine's page (through the tool runner's
``RoutineSource``: the owner's words, the step the card would show and the routine's skips today) and asks the bot's
own model: ``act_fits`` for an act, ``change_fits`` for a record. A ``fits`` keeps the verdict; anything else (no
source, no page, blank instructions, a "no", a tool call, a timeout, an error, an act that can't be read) is
``routine_skipped``: nothing runs, and the step rides on the verdict so the tool runner can keep it for the owner.
Past ``ROUTINE_SKIPS_PER_DAY_MAX`` skips today the reviewer is off for the routine (R3.2): an act parks on its card
and a change gets D3's refusal, with no model call; the same past ``ROUTINE_SKIPS_PER_RUN_MAX`` skips in one run,
since no further skip could be kept. A chain's page (step 5) may carry your own words at its root
instead (``consent_kind == "owner"``): with none of them it is a skip, again with no model call. A web search or page
that carries private names (task 7) is never judged by the model: it runs when the consenting words name every
carried entry, and is otherwise refused with ``ROUTINE_HIDDEN_EXIT_TEXT`` and no skip (owner, 2026-12-09)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Awaitable, Callable

from roost.approvals.models import PendingCall
from roost.approvals.preview import quoted_title
from roost.auto_review.rules import class_of
from roost.computer_use.commit_words import priced, shown_words
from roost.computer_use.fence import site_of
from roost.computer_use.models import ActResolution, PageTarget, resolution_from_json
from roost.computer_use.money_words import money_fact
from roost.llm.registry import check_model
from roost.llm.types import Model
from roost.privacy.constants import EXIT_TOOLS, HIDDEN_EXIT_TEXT
from roost.privacy.exits import named_in_words
from roost.routine_review.act_check import ActFacts, act_fits
from roost.routine_review.act_rules import PRESS, act_kind
from roost.routine_review.check import ChangeFacts, change_fits
from roost.routine_review.constants import ROUTINE_SKIPS_PER_DAY_MAX, ROUTINE_SKIPS_PER_RUN_MAX
from roost.routine_review.models import ConsentKind
from roost.routine_review.rules import ROUTINE_SKIP_ONLY_TOOLS
from roost.standing.guard import floor_ask
from roost.talk.verdict import TAINTED_CHANGE_TEXT, GateContext, Verdict

# A step's record is its task (its title is the task's), so its skip says so: "Delete a step in task: “…”".
STEP_TOOLS: frozenset[str] = frozenset({"update_step", "delete_step", "move_step"})
_STEP_IN_TASK = "in task"

ROUTINE_SKIPPED_TEXT = (
    "Skipped: this doesn't fit the routine's instructions, so I didn't change it; it's listed in "
    "the Report for the owner to run. Carry on with the rest."
)
# Owner, 2026-12-09 ("a routine is a confirmed job"): a search or page that would carry a private name the routine
# never names is refused, never kept as a skip: Do it on one could not help, since the run is over by then.
ROUTINE_HIDDEN_EXIT_TEXT = (
    "Not sent: that would send a private name to the web, and this routine's instructions don't name it. "
    "Carry on with the rest without it."
)
# Task 4: a routine, handoff or room never trashes mail; the owner decides on the kept skip.
SKIP_ONLY_TEXT = (
    "Skipped: moving mail to the trash always waits for the owner, so I didn't do it; it's listed for the owner "
    "to run. Carry on with the rest."
)
SEND_SKIP_TEXT = (
    "Skipped: sending mail always waits for the owner, so I didn't send it; it's listed for the owner to send. "
    "Carry on with the rest."
)
SHARE_SKIP_TEXT = (
    "Skipped: sharing a Google Drive file always waits for the owner, so I didn't share it; it's listed for the "
    "owner to share. Carry on with the rest."
)
FETCH_SKIP_TEXT = (
    "Skipped: downloading a file always waits for the owner, so I didn't download it; it's listed for the owner to "
    "download. Carry on with the rest."
)
_SKIP_ONLY_TEXTS = {"mail_send": SEND_SKIP_TEXT, "drive_share": SHARE_SKIP_TEXT, "fetch_file": FETCH_SKIP_TEXT}
ACT_SKIPPED_TEXT = (
    "Skipped: this doesn't fit the routine's instructions, so I didn't click it; it's listed in the Report for the "
    "owner to run. Carry on with the rest."
)


@dataclass(frozen=True)
class RoutinePage:
    """What the tool runner reads for one call: the owner's words for the routine and the card's step."""
    instructions: str
    allowances: tuple[str, ...]
    answers: tuple[str, ...]
    step: PendingCall
    record: str = ""        # the record's own stored title (ruling Q3); "" when none was found
    skips_today: int = 0    # the routine's skips since local midnight (R3.2, A7)
    consent_kind: ConsentKind = "routine"
    owner_words: tuple[str, ...] = ()   # consent_kind "owner": your own words at the root of a chain (step 5)
    skips_run: int = 0      # the skips this run already kept: at ROUTINE_SKIPS_PER_RUN_MAX the reviewer is not asked


RoutineSource = Callable[[], Awaitable[RoutinePage | None]]


def skipped(step: PendingCall | None = None, text: str = ROUTINE_SKIPPED_TEXT) -> Verdict:
    return Verdict("never", "routine_skipped", text, step=step)


def kept_step(page: RoutinePage) -> PendingCall:
    """The step a skip keeps: titled by the record's own stored title when one was read, so the owner's Do it is
    never blind to a bare id; its arguments stay the exact call the bot made."""
    if not page.record.strip():
        return page.step
    where = _STEP_IN_TASK if page.step.tool in STEP_TOOLS else ""
    return replace(page.step, title=quoted_title(page.step.tool, page.record, where=where))


def change_facts(name: str, page: RoutinePage) -> ChangeFacts:
    return ChangeFacts(page.instructions, page.allowances, page.answers, name, page.step.title, page.step.rows,
                       page.record, consent_kind=page.consent_kind, owner_words=page.owner_words)


def has_consent(page: RoutinePage) -> bool:
    """A routine's page needs its instructions; a chain rooted in your words needs at least one of them."""
    if page.consent_kind == "owner":
        return any(word.strip() for word in page.owner_words)
    return bool(page.instructions.strip())


def _button(r: ActResolution) -> str:
    target = r.target
    if target is None:
        return ""
    return target.form_submit_text if r.tool == "press_key" else shown_words(target)   # the card's order


def _both_names(target: PageTarget) -> str:
    """A button Roost can't read: its accessible name and what it shows, so neither can hide the other."""
    names = (" ".join(text.split()) for text in (target.text, target.visible_text))
    return " · ".join(dict.fromkeys(name for name in names if name))


def act_facts(page: RoutinePage) -> ActFacts | None:
    """The act as its frozen resolution says, never the model's words; None when it can't be read as a reviewed act.
    Its hosts are sites (``www.`` dropped), the form an allowance names them in."""
    if page.step.act is None:
        return None
    try:
        r = resolution_from_json(page.step.act)
    except ValueError:
        return None
    action = act_kind(r)
    if action is None:
        return None
    drafts = tuple((d.label, d.text) for d in page.step.drafts)
    # M2 (2026-11-27): a price is judged on the routine's own instructions; an allowance never covers an amount
    allowances = () if priced(r.target, class_of(r)) else page.allowances
    facts = ActFacts(page.instructions, allowances, page.answers, action, site_of(r.host), site_of(r.nav_host),
                     _button(r), drafts, drafts_cut=page.step.drafts_cut, money=money_fact(r.target))
    if action != PRESS or r.target is None:
        return facts
    return replace(facts, button=_both_names(r.target), in_dialog=r.target.in_dialog,
                   sends_form=r.target.is_form_submit)


def consenting_words(page: RoutinePage) -> tuple[str, ...]:
    """The words that consent for the run: the routine's instructions and allowances, or a chain's root words."""
    if page.consent_kind == "owner":
        return page.owner_words
    return (page.instructions, *page.allowances)


def exit_named(verdict: Verdict, page: RoutinePage) -> bool:
    """Private names (design §4): a web search or page that carries private names runs only when the consenting
    words name every carried entry (any of its spellings). Decided here with no model call."""
    return named_in_words(verdict.carried, consenting_words(page))


def old_verdict(page: RoutinePage, ctx: GateContext) -> Verdict:
    """The reviewer is off for the routine today (or this run): an act parks on its card, a web search or page that
    carries a private name is never sent (task 7), a change gets D3's refusal."""
    if page.step.act is not None:
        return floor_ask(ctx)
    if page.step.tool in EXIT_TOOLS:
        return Verdict("never", "hidden_exit", HIDDEN_EXIT_TEXT)
    return Verdict("never", "tainted_change", TAINTED_CHANGE_TEXT)


class RoutineReviewGuard:
    def __init__(self, worker: Model) -> None:
        self._worker = worker

    async def confirm(self, verdict: Verdict, name: str, ctx: GateContext,
                      source: RoutineSource | None) -> Verdict:
        """``verdict`` when the bot's own model says the call fits the routine, else ``routine_skipped``."""
        page = await source() if source is not None else None
        if page is None:
            return skipped()
        if page.skips_today >= ROUTINE_SKIPS_PER_DAY_MAX or page.skips_run >= ROUTINE_SKIPS_PER_RUN_MAX:
            return old_verdict(page, ctx)
        if name in EXIT_TOOLS:
            return verdict if exit_named(verdict, page) else Verdict("never", "hidden_exit", ROUTINE_HIDDEN_EXIT_TEXT)
        if name in ROUTINE_SKIP_ONLY_TOOLS:      # Trash: always the owner's (task 4), with no model call
            return skipped(kept_step(page), _SKIP_ONLY_TEXTS.get(name, SKIP_ONLY_TEXT))
        if not has_consent(page):
            return self._skip(page)
        if not await self._fits(name, page, ctx):
            return self._skip(page)
        return verdict

    async def _fits(self, name: str, page: RoutinePage, ctx: GateContext) -> bool:
        model_id = check_model(ctx.check_model)
        if page.step.act is None:
            return await change_fits(self._worker, change_facts(name, page), model_id=model_id,
                                     privacy=ctx.privacy)
        facts = act_facts(page) if page.consent_kind == "routine" else None   # acts: a routine's page only
        return facts is not None and await act_fits(self._worker, facts, model_id=model_id, privacy=ctx.privacy)

    @staticmethod
    def _skip(page: RoutinePage) -> Verdict:
        text = ACT_SKIPPED_TEXT if page.step.act is not None else ROUTINE_SKIPPED_TEXT
        return skipped(kept_step(page), text)
