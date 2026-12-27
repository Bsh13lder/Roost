"""``GateChecks`` — the model checks behind the gate's guarded reasons (``standing_ok``, ``owner_words``,
``buy_on_word``, ``auto_review``, ``checked_create``, ``routine_review``, ``owner_chat_review``, ``send_check``,
``agreed_work``): the lazily built guards, the ``_checked_*`` wrappers that fail
closed, and ``route``, which sends a pure verdict to the guard its reason names. Moved out of ``roost/talk/gate.py``
unchanged (smart reviewer 2, task 1)."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any, Mapping

from roost.agreed.guard import AgreedGuard, AgreedSource, unsure as agreed_unsure
from roost.auto_review.constants import WHY_REVIEWER_FAILED
from roost.auto_review.guard import AutoReviewGuard, ReviewSource, refused as review_refused
from roost.computer_use.models import ActResolution
from roost.config import Config
from roost.create_check.guard import REFUSED as CREATE_REFUSED
from roost.create_check.guard import CreateCheckGuard, OwnerSource
from roost.llm.types import Model, PrivacyScope
from roost.owner_review.guard import OwnerReviewGuard, OwnerReviewSource
from roost.owner_words.guard import OwnerWordsGuard, purchase_unsure
from roost.send_check.guard import SendCheckGuard, SendSource, unsure as send_unsure
from roost.routine_review.guard import RoutineReviewGuard, RoutineSource, skipped as routine_skipped
from roost.standing.guard import StandingGuard, floor_ask
from roost.talk.verdict import GateContext, Verdict

logger = logging.getLogger(__name__)


def _scoped(ctx: GateContext, user_id: str) -> GateContext:
    """``ctx`` naming this user, so a model check hides their listed names (private names)."""
    return ctx if ctx.privacy is not None else replace(ctx, privacy=PrivacyScope(user_id))

class GateChecks:
    def __init__(self, config: Config, *, standing: StandingGuard | None = None,
                 owner_words: OwnerWordsGuard | None = None, auto_review: AutoReviewGuard | None = None,
                 create_check: Model | None = None, routine_review: RoutineReviewGuard | None = None,
                 owner_review: OwnerReviewGuard | None = None, send_check: SendCheckGuard | None = None,
                 agreed: AgreedGuard | None = None) -> None:
        self._config = config
        self._agreed = agreed   # None: built on the first agreed_work verdict (agreed work, 2026-12-25)
        self._send_check = send_check   # None: built on the first send_check verdict (the Send check, 2026-12-21)
        self._owner_review = owner_review   # None: built on the first owner_chat_review verdict
        self._routine_review = routine_review   # None: built on the first routine_review verdict
        self._standing = standing    # None: built on the first standing_ok (the worker model, the bot's model id)
        self._owner_words = owner_words   # None: built on the first owner_words verdict (W2)
        self._auto_review = auto_review   # None: built on the first auto_review verdict (Full auto)
        self._create_check = None if create_check is None else CreateCheckGuard(create_check)

    async def route(self, user_id: str, verdict: Verdict, name: str, arguments: Mapping[str, Any],
                    ctx: GateContext, *, act: ActResolution | None = None, review: ReviewSource | None = None,
                    owner: OwnerSource | None = None, routine: RoutineSource | None = None,
                    owner_review: OwnerReviewSource | None = None, send: SendSource | None = None,
                    agreed: AgreedSource | None = None) -> Verdict:
        """Send a pure verdict to the guard its reason names; any other reason passes through."""
        if verdict.reason == "standing_ok":
            return await self._checked_standing(user_id, verdict, arguments, ctx, act)
        if verdict.reason == "owner_words":
            return await self._checked_owner_words(user_id, verdict, arguments, ctx, act)
        if verdict.reason == "buy_on_word":
            return await self._checked_purchase(user_id, verdict, ctx, act)
        if verdict.reason == "auto_review":
            return await self._checked_auto_review(user_id, verdict, arguments, ctx, act, review)
        if verdict.reason == "checked_create":
            return await self._checked_create(user_id, verdict, arguments, owner, ctx.check_model)
        if verdict.reason == "routine_review":
            return await self._checked_routine(user_id, verdict, name, ctx, routine)
        if verdict.reason == "send_check":
            return await self._checked_send(user_id, verdict, ctx, send)
        if verdict.reason == "agreed_work":
            return await self._checked_agreed(user_id, verdict, ctx, agreed)
        if verdict.reason == "owner_chat_review":
            return await self._checked_owner_review(user_id, verdict, name, ctx, owner_review)
        return verdict

    def _agreed_guard(self) -> AgreedGuard:
        if self._agreed is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._agreed = AgreedGuard(make_worker_model(self._config))
        return self._agreed

    async def _checked_agreed(self, user_id: str, verdict: Verdict, ctx: GateContext,
                              source: AgreedSource | None) -> Verdict:
        """The bot's own model says you agreed to the job it saves; anything else is its proposal card."""
        try:
            return await self._agreed_guard().confirm(verdict, _scoped(ctx, user_id), source)
        except Exception as exc:
            logger.warning("The agreed check failed for user %s: %s", user_id, type(exc).__name__)
            return agreed_unsure()

    def _send_guard(self) -> SendCheckGuard:
        if self._send_check is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._send_check = SendCheckGuard(make_worker_model(self._config))
        return self._send_check

    async def _checked_send(self, user_id: str, verdict: Verdict, ctx: GateContext,
                            source: SendSource | None) -> Verdict:
        """The Send check: the bot's own model says your words ask to send this text now; anything else is the card."""
        try:
            return await self._send_guard().confirm(verdict, _scoped(ctx, user_id), source)
        except Exception as exc:
            logger.warning("The send check failed for user %s: %s", user_id, type(exc).__name__)
            return send_unsure(ctx)

    def _owner_review_guard(self) -> OwnerReviewGuard:
        if self._owner_review is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._owner_review = OwnerReviewGuard(make_worker_model(self._config))
        return self._owner_review

    async def _checked_owner_review(self, user_id: str, verdict: Verdict, name: str, ctx: GateContext,
                                    source: OwnerReviewSource | None) -> Verdict:
        """Your own chat: the bot's own model says your words ask for the card's step; anything else is the card."""
        try:
            return await self._owner_review_guard().confirm(verdict, name, _scoped(ctx, user_id), source)
        except Exception as exc:
            logger.warning("The owner-chat review failed for user %s: %s", user_id, type(exc).__name__)
            return floor_ask(ctx)

    def _review_guard(self) -> AutoReviewGuard:
        if self._auto_review is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._auto_review = AutoReviewGuard(make_worker_model(self._config))
        return self._auto_review

    async def _checked_auto_review(self, user_id: str, verdict: Verdict, arguments: Mapping[str, Any],
                                   ctx: GateContext, act: ActResolution | None,
                                   review: ReviewSource | None) -> Verdict:
        """Full auto: a reviewer (the bot's own model) says this unknown button is safe; anything else is the hard-floor ask."""
        try:
            return await self._review_guard().confirm(verdict, arguments, _scoped(ctx, user_id), act, review)
        except Exception as exc:
            logger.warning("The auto-review check failed for user %s: %s", user_id, type(exc).__name__)
            return review_refused(ctx, WHY_REVIEWER_FAILED)

    def _create_guard(self) -> CreateCheckGuard:
        if self._create_check is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._create_check = CreateCheckGuard(make_worker_model(self._config))
        return self._create_check

    async def _checked_create(self, user_id: str, verdict: Verdict, arguments: Mapping[str, Any],
                              owner: OwnerSource | None, model_id: str | None) -> Verdict:
        """The bot's own model says the bot fits your own words; anything else is the refusal that points to suggest_bot."""
        try:
            return await self._create_guard().confirm(verdict, arguments, owner, model_id=model_id,
                                                      privacy=PrivacyScope(user_id))
        except Exception as exc:
            logger.warning("The create check failed for user %s: %s", user_id, type(exc).__name__)
            return CREATE_REFUSED

    def _owner_guard(self) -> OwnerWordsGuard:
        if self._owner_words is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._owner_words = OwnerWordsGuard(make_worker_model(self._config))
        return self._owner_words

    async def _checked_owner_words(self, user_id: str, verdict: Verdict, arguments: Mapping[str, Any],
                                   ctx: GateContext, act: ActResolution | None) -> Verdict:
        """W2: the bot's own model confirms your words ask for this act; anything else is the hard-floor ask."""
        try:
            return await self._owner_guard().confirm(verdict, arguments, _scoped(ctx, user_id), act)
        except Exception as exc:
            logger.warning("The owner words check failed for user %s: %s", user_id, type(exc).__name__)
            return floor_ask(ctx)

    async def _checked_purchase(self, user_id: str, verdict: Verdict, ctx: GateContext,
                                act: ActResolution | None) -> Verdict:
        """Buy on your word: the bot's own model confirms your words ask for this purchase; anything else is the card."""
        try:
            return await self._owner_guard().confirm_purchase(verdict, _scoped(ctx, user_id), act)
        except Exception as exc:
            logger.warning("The purchase words check failed for user %s: %s", user_id, type(exc).__name__)
            return purchase_unsure(ctx, WHY_REVIEWER_FAILED)

    def _routine_guard(self) -> RoutineReviewGuard:
        if self._routine_review is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            self._routine_review = RoutineReviewGuard(make_worker_model(self._config))
        return self._routine_review

    async def _checked_routine(self, user_id: str, verdict: Verdict, name: str, ctx: GateContext,
                               routine: RoutineSource | None) -> Verdict:
        """The bot's own model says the change fits the routine; anything else is skipped, never run."""
        try:
            return await self._routine_guard().confirm(verdict, name, _scoped(ctx, user_id), routine)
        except Exception as exc:
            logger.warning("The routine review failed for user %s: %s", user_id, type(exc).__name__)
            return routine_skipped()

    def _standing_guard(self) -> StandingGuard:
        if self._standing is None:
            from roost.llm.registry import make_worker_model   # here: scripted mode never imports the SDK
            from roost.standing.store import PermissionStore
            self._standing = StandingGuard(PermissionStore(self._config), make_worker_model(self._config))
        return self._standing

    async def _checked_standing(self, user_id: str, verdict: Verdict, arguments: Mapping[str, Any],
                                ctx: GateContext, act: ActResolution | None) -> Verdict:
        """Steps 2 and 3: a standing_ok is re-checked live and by the bot's own model; it can only stay or become the ask."""
        try:
            return await self._standing_guard().confirm(user_id, verdict, arguments, _scoped(ctx, user_id), act)
        except Exception as exc:
            logger.warning("The standing check failed for user %s: %s", user_id, type(exc).__name__)
            return floor_ask(ctx)
