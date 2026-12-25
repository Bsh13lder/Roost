"""``RoutineReads``: the owner's words for one routine, read when the reviewer runs (never earlier).

``StoreRoutineReads`` reads the routine's instructions, the live allowances' words (Roost's own), the owner's
earlier answers to the routine's questions and how many skips the routine kept since local midnight (R3.2), each
through a ``user_id``-scoped store; ``with_run_skips`` adds how many this run kept. Another user's routine, or a
deleted one, reads as ``None``, which the reviewer treats as a skip."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Protocol

from roost.routine_review.constants import ROUTINE_REVIEW_ANSWERS_MAX
from roost.routine_review.models import ConsentKind
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import AnswerLine
from roost.routines.store import RoutineStore
from roost.timezones import local_tz

AnswersFor = Callable[[str, str], Awaitable[Sequence[AnswerLine]]]   # (user_id, routine_id) -> its last answers


@dataclass(frozen=True)
class RoutineConsent:
    instructions: str
    allowances: tuple[str, ...]
    answers: tuple[str, ...]
    skips_today: int = 0
    consent_kind: ConsentKind = "routine"
    owner_words: tuple[str, ...] = ()   # consent_kind "owner": your own words at the root of a chain (step 5)
    skips_run: int = 0                  # the skips this run already kept (``with_run_skips``)


def local_midnight_utc(now: datetime | None = None) -> str:
    """Today's local midnight (the account's zone) as a UTC ISO time, the form skips' ``created_at`` is kept in."""
    local = (now or datetime.now(timezone.utc)).astimezone(local_tz())
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).isoformat()


async def with_run_skips(consent: RoutineConsent | None, review: RoutineReviewStore | None, user_id: str,
                         run_id: str | None) -> RoutineConsent | None:
    """``consent`` with the number of skips this run already kept, so past the run's cap the reviewer is not asked."""
    if consent is None or review is None or run_id is None:
        return consent
    return replace(consent, skips_run=await review.count_for_run(user_id, run_id))


class RoutineReads(Protocol):
    async def page(self, user_id: str, routine_id: str) -> RoutineConsent | None: ...


class StoreRoutineReads:
    def __init__(self, routines: RoutineStore, review: RoutineReviewStore, *, answers: AnswersFor | None = None) -> None:
        self._routines = routines
        self._review = review
        self._answers = answers

    async def page(self, user_id: str, routine_id: str) -> RoutineConsent | None:
        routine = await self._routines.get(user_id, routine_id)
        if routine is None:
            return None
        allowed = await self._review.live_allowances(user_id, routine_id)
        answers = tuple(await self._answers(user_id, routine_id)) if self._answers is not None else ()
        today = await self._review.count_today(user_id, routine_id, since_utc=local_midnight_utc())
        return RoutineConsent(routine.instructions, tuple(a.words for a in allowed),
                              tuple(a.text for a in answers[:ROUTINE_REVIEW_ANSWERS_MAX]), today)
