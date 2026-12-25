"""Settings → Claude: log Roost in to Claude from the phone (owner, 2026-11-12; ``roost/llm/claude_login.py``).

- ``GET /api/claude-login``: ``{"status", "logged_in", "pending"}`` (the status as ``make claude-status`` says it).
- ``POST /api/claude-login/start``: ``{"url"}``, the Claude sign-in link the CLI printed.
- ``POST /api/claude-login/code`` ``{"code"}``: the code Claude showed after signing in; 400 in plain words when it
  didn't log in. The body is validated by hand, so a refusal never echoes the code."""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.constants import CLAUDE_LOGIN_CODE_MAX
from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.llm.claude_login import ClaudeLoginError, clean_code, is_logged_in

claude_login_router = APIRouter(prefix="/api/claude-login", tags=["claude-login"])

BAD_CODE_SHAPE_TEXT: Final = "That doesn't look like a Claude code. Copy the whole code Claude shows and paste it."


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    code: str = Field(min_length=1, max_length=CLAUDE_LOGIN_CODE_MAX + 64)


class LoginOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: str
    logged_in: bool
    pending: bool


class LinkOut(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str


def _out(request: Request) -> LoginOut:
    login = request.app.state.claude_login
    status = login.status()
    return LoginOut(status=status, logged_in=is_logged_in(status), pending=login.pending)


async def _code(request: Request) -> str:
    """The cleaned code, or a 422 that never says what was sent."""
    try:
        code = clean_code(CodeIn.model_validate(await request.json()).code)
    except (ValueError, ValidationError):
        code = None
    if code is None:
        raise HTTPException(status_code=422, detail=[{"loc": ["body", "code"], "msg": BAD_CODE_SHAPE_TEXT}])
    return code


@claude_login_router.get("")
async def get_claude_login(request: Request, user: CurrentUser) -> LoginOut:
    return _out(request)


@claude_login_router.post("/start", dependencies=[RequireOrigin])
async def start_claude_login(request: Request, user: CurrentUser) -> LinkOut:
    try:
        return LinkOut(url=await request.app.state.claude_login.start())
    except ClaudeLoginError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@claude_login_router.post("/code", dependencies=[RequireOrigin])
async def finish_claude_login(request: Request, user: CurrentUser) -> LoginOut:
    code = await _code(request)
    try:
        await request.app.state.claude_login.finish(code)
    except ClaudeLoginError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return _out(request)
