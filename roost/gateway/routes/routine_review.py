"""Skipped routine changes and a routine's allowances over HTTP (smart reviewer, Task 6).

- ``GET /api/routine-skips?state=open`` (the default): your open skips; ``?ids=a,b``: those skips in any state (the
  Report's chips read them), an unknown or another user's id left out.
- ``POST /api/routine-skips/{id}/do``: run exactly the stored change (a skipped click re-runs on the same control,
  or ends ``failed``); ``/allow``: Always for this routine, then Do it; ``/dismiss``. Do it and Always answer the skip
  as it ended plus ``text``, the run's own words (why it failed). A closed skip is 409, Always on a skip that is not
  a routine's own is 409 (``SKIP_NO_ALWAYS_TEXT``), a skipped Send with text no card showed is 409
  (``SKIP_NOT_SHOWN_TEXT``; its ``can_do`` is false), Always on a routine with no room for another allowance is 409
  (``SKIP_ALLOWANCES_FULL_TEXT``), a skip whose stored change can't be read is 422.
- ``GET /api/routines/{id}/allowances``: the routine's live allowances in Roost's own words;
  ``DELETE /api/routines/{id}/allowances/{allowance_id}``: revoke one (204).

Every route has ``CurrentUser`` and every change ``RequireOrigin``; a skip, routine or allowance that is not the
user's is 404, never the object."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response

from roost.constants import MAX_RECORD_ID_LENGTH
from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.routine_review.constants import ROUTINE_SKIPS_LIST_MAX
from roost.routine_review.models import RoutineSkip, allowance_out, skip_out
from roost.routines.models import Routine
from roost.routine_review.service import (
    SKIP_ALLOWANCES_FULL_TEXT, SKIP_CLOSED_TEXT, SKIP_NO_ALWAYS_TEXT, SKIP_NOT_SHOWN_TEXT, SKIP_UNREADABLE_TEXT,
    RoutineReviewService, SkipAllowancesFull, SkipClosed, SkipDone, SkipNoAlways, SkipNotShown, SkipUnreadable,
)

routine_review_router = APIRouter(prefix="/api", tags=["routine-review"])

SKIP_NOT_FOUND = "Skipped change not found"
ROUTINE_NOT_FOUND = "Routine not found"
ALLOWANCE_NOT_FOUND = "Allowance not found"
TOO_MANY_IDS = f"Ask for at most {ROUTINE_SKIPS_LIST_MAX} skipped changes at once."
_IDS_MAX_CHARS = ROUTINE_SKIPS_LIST_MAX * (MAX_RECORD_ID_LENGTH + 1)


def _service(request: Request) -> RoutineReviewService:
    return request.app.state.routine_review


def _ids(raw: str) -> tuple[str, ...]:
    ids = tuple(part.strip() for part in raw.split(",") if part.strip())
    if len(ids) > ROUTINE_SKIPS_LIST_MAX or any(len(one) > MAX_RECORD_ID_LENGTH for one in ids):
        raise HTTPException(status_code=422, detail=TOO_MANY_IDS)
    return ids


def skips_json(skips: tuple[RoutineSkip, ...]) -> list[dict[str, Any]]:
    return [skip_out(skip).model_dump(mode="json") for skip in skips]


@routine_review_router.get("/routine-skips")
async def list_skips(
    request: Request, user: CurrentUser, state: Literal["open"] = "open",
    ids: str | None = Query(default=None, max_length=_IDS_MAX_CHARS),
) -> dict[str, Any]:
    service = _service(request)
    found = await service.by_ids(user.id, _ids(ids)) if ids is not None else await service.list_open(user.id)
    return {"skips": skips_json(found)}


def _done_json(done: SkipDone) -> dict[str, Any]:
    return {"skip": skip_out(done.skip).model_dump(mode="json"), "text": done.text}


async def _run(service: RoutineReviewService, user_id: str, skip_id: str, action: str) -> dict[str, Any] | None:
    if action == "allow":
        pair = await service.allow_and_do(user_id, skip_id)
        return None if pair is None else {**_done_json(pair[1]),
                                          "allowance": allowance_out(pair[0]).model_dump(mode="json")}
    if action == "do":
        done = await service.do(user_id, skip_id)
        return None if done is None else _done_json(done)
    dismissed = await service.dismiss(user_id, skip_id)
    return None if dismissed is None else {"skip": skip_out(dismissed).model_dump(mode="json")}


async def _answer(request: Request, user_id: str, skip_id: str, action: str) -> dict[str, Any]:
    try:
        found = await _run(_service(request), user_id, skip_id, action)
    except SkipClosed:
        raise HTTPException(status_code=409, detail=SKIP_CLOSED_TEXT) from None
    except SkipNoAlways:
        raise HTTPException(status_code=409, detail=SKIP_NO_ALWAYS_TEXT) from None
    except SkipNotShown:
        raise HTTPException(status_code=409, detail=SKIP_NOT_SHOWN_TEXT) from None
    except SkipAllowancesFull:
        raise HTTPException(status_code=409, detail=SKIP_ALLOWANCES_FULL_TEXT) from None
    except SkipUnreadable:
        raise HTTPException(status_code=422, detail=SKIP_UNREADABLE_TEXT) from None
    if found is None:
        raise HTTPException(status_code=404, detail=SKIP_NOT_FOUND)
    return found


@routine_review_router.post("/routine-skips/{skip_id}/do", dependencies=[RequireOrigin])
async def do_skip(skip_id: str, request: Request, user: CurrentUser) -> dict[str, Any]:
    return await _answer(request, user.id, skip_id, "do")


@routine_review_router.post("/routine-skips/{skip_id}/allow", dependencies=[RequireOrigin])
async def allow_skip(skip_id: str, request: Request, user: CurrentUser) -> dict[str, Any]:
    return await _answer(request, user.id, skip_id, "allow")


@routine_review_router.post("/routine-skips/{skip_id}/dismiss", dependencies=[RequireOrigin])
async def dismiss_skip(skip_id: str, request: Request, user: CurrentUser) -> dict[str, Any]:
    return await _answer(request, user.id, skip_id, "dismiss")


async def _own_routine(request: Request, user_id: str, routine_id: str) -> Routine:
    routine = await request.app.state.routine_store.get(user_id, routine_id)
    if routine is None:
        raise HTTPException(status_code=404, detail=ROUTINE_NOT_FOUND)
    return routine


@routine_review_router.get("/routines/{routine_id}/allowances")
async def list_allowances(routine_id: str, request: Request, user: CurrentUser) -> dict[str, Any]:
    await _own_routine(request, user.id, routine_id)
    found = await _service(request).allowances(user.id, routine_id)
    return {"allowances": [allowance_out(a).model_dump(mode="json") for a in found]}


@routine_review_router.delete("/routines/{routine_id}/allowances/{allowance_id}", status_code=204,
                              dependencies=[RequireOrigin])
async def revoke_allowance(routine_id: str, allowance_id: str, request: Request, user: CurrentUser) -> Response:
    routine = await _own_routine(request, user.id, routine_id)
    if not await _service(request).revoke(user.id, routine_id, allowance_id):
        raise HTTPException(status_code=404, detail=ALLOWANCE_NOT_FOUND)
    await request.app.state.events.publish(user.id, {"type": "routines_changed", "bot_id": routine.bot_id})
    return Response(status_code=204)
