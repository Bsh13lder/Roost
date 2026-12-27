"""``CardSteps`` — the part of ``ToolRunner`` that turns an ``ask`` or ``plan`` verdict into the step a card shows:
parking a call, planning it, building its step, the Mac floor check, the routine run's reviewer source and the
owner-chat reviewer's source. A mixin,
moved out of ``roost/talk/tool_runner.py`` unchanged (smart reviewer 2, task 1); it reads the runner's own state
(``_approval``, ``_domain``, ``_routine_review``, ``_owner``, ``_chain_items``, ``_chain_root``, ``_hidden``, ``parked``,
``plan``)."""

from __future__ import annotations

from dataclasses import replace

from roost.agreed.constants import AGREED_TOOLS
from roost.agreed.guard import AgreedSource
from roost.approvals import topics
from roost.approvals.floor import hard_floor
from roost.approvals.models import CardTooBig, PendingCall, steps_json
from roost.approvals.preview import preview_call
from roost.approvals.rows import with_rows
from roost.approvals.texts import CANT_SHOW_TEXT, CARD_TOO_BIG_TEXT, NOT_ASKABLE_TEXT, PARKED_TEXT, PLANNED_TEXT
from roost.computer_use.runner_cards import ConsentRead
from roost.llm.types import ToolCallRequested
from roost.owner_review.guard import OwnerReviewPage, OwnerReviewSource
from roost.owner_review.run import call_key, may_review_again
from roost.privacy.constants import EXIT_TOOLS
from roost.privacy.exits import carried_entries, exit_step
from roost.routine_review.guard import RoutineSource
from roost.routine_review.reads import RoutineConsent, with_run_skips
from roost.routine_review.run import keep_skip
from roost.routine_review.chain import ChainRoot
from roost.routine_review.sources import RootRead, review_source, skip_place
from roost.talk.domain_tools import RecordContext
from roost.talk.new_site import page_step
from roost.talk.tool_catalog import CATALOG
from roost.talk.verdict import Verdict


class CardSteps:
    def _routine_id(self) -> str:
        standing = self._approval.standing if self._approval is not None else None
        return standing.routine_id if standing is not None else ""

    def _routine_source(self, call: ToolCallRequested) -> RoutineSource | None:
        """A routine run's reviewer page for ``call``, or a handoff or room run's (consent at its chain's root)."""
        ctx = self._record_context()
        return review_source(self._routine_review, self._domain, routine_id=self._routine_id(),
                             chain_root=self._chain_root_read(), call=call, ctx=ctx,
                             step=lambda: self._pending_for(call, ctx))

    def _chain_root_read(self) -> RootRead | None:
        """A handoff or room run's chain root, walked once on first use and kept for the run (its items never
        change while it runs); ``None`` outside a chain or with no chain reads wired."""
        kit = self._routine_review
        if not self._chain_items or kit is None or kit.chains is None:
            return None
        chains = kit.chains

        async def read() -> ChainRoot | None:
            if self._chain_root is None:
                self._chain_root = (await chains.root(self._user_id, self._chain_items),)
            return self._chain_root[0]
        return read

    async def _keep_skip(self, verdict: Verdict) -> str:
        """Keep a ``routine_skipped`` call for you: in its routine's name, or a chain's (its source and your chat)."""
        place = await skip_place(routine_id=self._routine_id(), chain_root=self._chain_root_read())
        return await keep_skip(self._routine_review, verdict, self._record_context(), place.routine_id,
                               events=self._events, source=place.source, chat_thread_id=place.chat_thread_id)

    def _owner_review_source(self, call: ToolCallRequested) -> OwnerReviewSource | None:
        """The owner-chat reviewer's page for ``call``: your newest own messages (the create check's source) and the
        step its Ask card would show, read only when the gate asks for it; ``None`` when the card can't be built, or when
        this run already ran ``OWNER_REVIEW_PER_RUN_MAX`` reviewed steps or this very call (then it is the card)."""
        if self._owner is None or not may_review_again(self._owner_reviewed, call_key(call.name, call.arguments)):
            return None      # no source: the guard shows the card
        ctx, owner = self._record_context(), self._owner

        async def read() -> OwnerReviewPage | None:
            step = await self._pending_for(call, ctx)
            if isinstance(step, str):
                return None
            return OwnerReviewPage(await owner(), step)
        return read

    def _agreed_source(self, call: ToolCallRequested) -> AgreedSource | None:
        """The agreed check's page for a routine this call would write; ``None`` for any other call."""
        if call.name not in AGREED_TOOLS or self._thread_id is None:
            return None
        return self._gate.agreed_source(self._user_id, self._thread_id, self._bot_id, call.arguments)

    def _routine_consent(self) -> ConsentRead | None:
        """A routine run's owner words for the routine reviewer of an act (step 3), read only when it reviews, with the
        skips this run already kept."""
        if self._routine_review is None or not self._routine_id():
            return None
        kit, user_id, routine_id = self._routine_review, self._user_id, self._routine_id()
        run_id = self._record_context().run_id   # the run keep_skip counts skips in

        async def read() -> RoutineConsent | None:
            return await with_run_skips(await kit.reads.page(user_id, routine_id), kit.store, user_id, run_id)
        return read

    def _cards_open(self) -> bool:
        return self._approval is not None and self._approval.cards

    async def _resolved_floor(self, call: ToolCallRequested) -> bool:
        """True when a Mac write's RESOLVED text (what it would add, not its argument fragments) hits the floor. A
        tool whose floor is fixed (``FLOOR_TOOLS``: fetch_file) was already judged at it by the gate."""
        if (self._approval is None or self._domain is None or not self._domain.handles(call.name)
                or CATALOG[call.name].kind == "read" or topics.topic_of(call.name) != "files"
                or call.name in topics.FLOOR_TOOLS):
            return False
        ctx = self._record_context()
        pending = await self._domain.prepare(call.name, dict(call.arguments), ctx)
        return isinstance(pending, PendingCall) and pending.floor is not None

    async def _park(self, call: ToolCallRequested, *, open_url: str | None = None) -> str:
        """An ``ask`` verdict: remember the call as the step the card will show, and stop the run after this
        step. A handler may refuse first with a plain sentence (no card). An address off the link scope is the
        Open card's step, built from the canonical address the gate checked."""
        ctx = self._record_context()
        pending = page_step(open_url) if open_url is not None else await self._pending_for(call, ctx)
        if isinstance(pending, str):
            return pending
        floor = None
        if self._approval is not None and CATALOG[call.name].kind != "read":
            floor = hard_floor(call.name, call.arguments, self._approval)
        pending = replace(pending, floor=floor or pending.floor)
        try:
            steps_json((pending,))
        except CardTooBig:
            return CARD_TOO_BIG_TEXT
        self.parked = pending
        await self._announce("asking you")
        return PARKED_TEXT

    async def _plan_step(self, call: ToolCallRequested) -> str:
        """A ``plan`` verdict: build the step the Proposal card will show and keep it. Nothing runs."""
        ctx = self._record_context()
        pending = await self._pending_for(call, ctx)
        if isinstance(pending, str):
            return pending
        longer = self.plan.add(replace(pending, floor=None))
        try:
            steps_json(longer.steps)
        except CardTooBig:
            return CARD_TOO_BIG_TEXT
        self.plan = longer
        if self._approval is not None:
            self._approval = replace(self._approval, plan_steps=len(longer.steps))
        return PLANNED_TEXT.format(n=len(longer.steps))

    async def _exit_step(self, call: ToolCallRequested) -> PendingCall | str | None:
        """Private names (task 7): the card's step for a web search or page that carries a private value; ``None``
        for any other call."""
        if call.name not in EXIT_TOOLS or self._hidden is None:
            return None
        carried = carried_entries(call.arguments, await self._hidden())
        if not carried:
            return None
        step = exit_step(call.name, call.arguments, carried)
        return CANT_SHOW_TEXT if step is None else step

    async def _pending_for(self, call: ToolCallRequested, ctx: RecordContext) -> PendingCall | str:
        exit_card = await self._exit_step(call)
        if exit_card is not None:
            return exit_card
        if self._domain is None or not self._domain.handles(call.name):
            return NOT_ASKABLE_TEXT      # a tool a card can't run later (the team's): never parked half-done
        prepared = await self._domain.prepare(call.name, dict(call.arguments), ctx)
        if isinstance(prepared, str):
            return prepared
        step = prepared if prepared is not None else preview_call(call.name, call.arguments, topics.topic_of(call.name))
        shown = with_rows(step)      # every stored argument becomes a row, or there is no card
        return CANT_SHOW_TEXT if shown is None else shown
