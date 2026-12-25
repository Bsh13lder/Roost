"""The step an act's Ask card shows, and what a routine run's reviewer reads for the same act.

``card_step`` builds the step from the page's resolution (moved out of ``ComputerUse._park`` unchanged, smart reviewer
2, task 1). ``ActCards`` is a mixin of ``ComputerUse`` (``roost/computer_use/runner.py``): ``_card_step`` is that step
made to fit a card (a picture that makes it too big is dropped), and ``_act_source`` is a routine run's reviewer page
for one act (step 3, R3.1), read only when the gate asks for it. ``skip_outcome`` is what an act the reviewer skipped
hands back to the tool runner."""

from __future__ import annotations

import base64
from dataclasses import replace
from typing import Awaitable, Callable

from roost.approvals.models import CardTooBig, DraftBox, PendingCall, steps_json
from roost.approvals.rows import with_rows
from roost.approvals.texts import CARD_TOO_BIG_TEXT, NEEDS_YOUR_OK_TEXT, UNSURE_BUTTON_TEXT, UNSURE_SEND_TEXT
from roost.auto_review.constants import AUTO_REVIEW_UNSURE, WHY_SEND_UNSURE
from roost.computer_use.fence import SiteFence
from roost.computer_use.gate_rules import floor_of, typed_chars_of
from roost.computer_use.lines import card_title
from roost.computer_use.models import ActResolution, resolution_to_json
from roost.computer_use.outcome import CuOutcome
from roost.computer_use.texts import NO_SCREEN_TEXT, REVIEWED_DRAFT_CHANGED_TEXT
from roost.llm.types import ToolCallRequested
from roost.routine_review.guard import ACT_SKIPPED_TEXT, RoutinePage, RoutineSource
from roost.routine_review.reads import RoutineConsent
from roost.routine_review.run import act_page
from roost.talk.verdict import Verdict

ConsentRead = Callable[[], Awaitable[RoutineConsent | None]]   # a routine run's owner words, read only on review


def card_step(call: ToolCallRequested, r: ActResolution, fence: SiteFence | None,
              drafts: tuple[DraftBox, ...], tainted: bool, text_basis: bool, *,
              drafts_cut: bool = False) -> PendingCall | str:
    """The step the card shows (rows included), or the plain sentence when it can't show one.
    ``text_basis`` is the card's "based on outside content" mark, already reckoned from the run's taint."""
    typed = typed_chars_of(call.name, call.arguments)
    step = PendingCall(
        tool=call.name, arguments=dict(call.arguments), topic="browsing", title=card_title(call.name, r, call.arguments),
        floor=floor_of(r, fence, typed_chars=typed), tainted_basis=text_basis,
        crop=base64.b64encode(r.crop).decode("ascii") if r.crop else None, act=resolution_to_json(r),
        drafts=drafts, drafts_cut=drafts_cut,
    )
    shown = with_rows(step)
    return NO_SCREEN_TEXT if shown is None else shown


def unsure_step(shown: PendingCall | str, why: str) -> PendingCall | str:
    """The card of a button the reviewer would not let run says so; any other step is unchanged."""
    if not isinstance(shown, str) and why == WHY_SEND_UNSURE:     # the Send check (owner, 2026-12-21)
        return replace(shown, detail=UNSURE_SEND_TEXT)
    if isinstance(shown, str) or why not in AUTO_REVIEW_UNSURE:
        return shown
    return replace(shown, detail=UNSURE_BUTTON_TEXT)


def skip_outcome(verdict: Verdict) -> CuOutcome:
    """A routine act the reviewer skipped: the step rides on the outcome for the tool runner to keep; with no step
    (no page could be read) nothing is kept, so the bot is told the act needs the owner's OK."""
    if verdict.step is None:
        return CuOutcome(NEEDS_YOUR_OK_TEXT, review_skip=True)
    return CuOutcome(verdict.text or ACT_SKIPPED_TEXT, skipped=verdict.step, review_skip=True)


class ActCards:
    """Reads ``ComputerUse``'s own state: ``_fence``, ``_drafts_read``, ``_text_basis`` and ``_drafts_still``; keeps the
    step the routine reviewer judged in ``_reviewed`` (None until a review reads one)."""

    _reviewed: PendingCall | None = None

    async def _reviewed_text_changed(self) -> str | None:
        """After a ``routine_review`` fits: the sentence when a box the reviewer read no longer holds that text (a
        page script may rewrite it during the model call), else None. Nothing is clicked then."""
        step = self._reviewed
        if step is None or not step.drafts:
            return None
        changed = await self._drafts_still(step.drafts)
        return REVIEWED_DRAFT_CHANGED_TEXT.format(label=changed) if changed else None

    async def _card_step(self, call: ToolCallRequested, r: ActResolution, tainted: bool) -> PendingCall | str:
        """The step this act's Ask card shows (a routine skip keeps the same), or the sentence why there is none."""
        drafts = await self._drafts_read(r)
        again, around = await self._again(r, dict(call.arguments), drafts.boxes)      # what a late Yes may do
        r = replace(r, again=again, around=around)
        basis = self._text_basis(r, str(call.arguments.get("text", "")), drafts.boxes, tainted)
        shown = card_step(call, r, self._fence, drafts.boxes, tainted, basis, drafts_cut=drafts.cut)
        if isinstance(shown, str):
            return shown
        try:
            steps_json((shown,))
        except CardTooBig:
            shown = replace(shown, crop=None)            # the card still asks, with its words and no picture
            try:
                steps_json((shown,))
            except CardTooBig:
                return CARD_TOO_BIG_TEXT
        return shown

    def _act_source(self, call: ToolCallRequested, r: ActResolution, tainted: bool,
                    consent: ConsentRead | None) -> RoutineSource | None:
        """A routine run's reviewer page for this act, read only when the gate asks: the routine's words and the
        exact step the act's Ask card would show (its frozen resolution, the typed boxes and the crop)."""
        if consent is None:
            return None

        async def page() -> RoutinePage | None:
            words = await consent()
            if words is None:
                return None
            step = await self._card_step(call, r, tainted)
            if isinstance(step, str):
                return None
            self._reviewed = step            # the boxes the reviewer read are checked again before the click
            return act_page(words, step)
        return page
