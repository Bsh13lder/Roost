"""The spend limit over HTTP (docs/plans/2026-12-10-roost-buy-on-your-word-design.md):

- ``GET /api/purchases/limit``: the most one purchase may cost on your word (the default until you set one).
- ``PUT /api/purchases/limit``: set it; 0 means every purchase asks.

The limit is the signed-in user's own; no id is taken from the request. The body's type is pydantic's to check; its
range is ``checked_limit``'s, because FastAPI's own 422 echoes the input and cannot be written for NaN or Infinity
(a bare ``NaN`` in the body would answer 500)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.purchases.limit_store import SpendLimitInvalid, SpendLimitStore

purchases_router = APIRouter(tags=["purchases"])


class LimitIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    limit: float


class LimitOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    limit: float


def _store(request: Request) -> SpendLimitStore:
    return request.app.state.spend_limit


@purchases_router.get("/api/purchases/limit")
async def read_limit(request: Request, user: CurrentUser) -> LimitOut:
    return LimitOut(limit=await _store(request).get(user.id))


@purchases_router.put("/api/purchases/limit", dependencies=[RequireOrigin])
async def set_limit(body: LimitIn, request: Request, user: CurrentUser) -> LimitOut:
    try:
        return LimitOut(limit=await _store(request).set(user.id, body.limit))
    except SpendLimitInvalid as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
