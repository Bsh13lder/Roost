"""``TechnicianTools``: connect_claude_code, claude_code, claude_code_status and sign_out_claude_code
(docs/plans/2026-11-18-roost-technician.md, Task 4), following ``roost/apps/tools.py``.

connect_claude_code and sign_out_claude_code never run from ``run``: the gate always asks, ``prepare`` builds the
Allow card, and only ``execute``, after the owner's Allow on exactly that stored call, reaches the keeper. Connecting
turns Internet in the workspace on first, through the same ``WorkspaceInternet`` as the owner's switch.
claude_code starts a Claude Code background job (the keeper's ``coder`` user) in a folder of the bot's workspace;
it runs in a clean run, asks in a tainted one (your own chat included, final fix I3) and counts against the run's
program cap.
claude_code_status says two facts, installed and signed in, and nothing else."""

from __future__ import annotations

from typing import Any, Callable, Mapping, Protocol

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError, field_validator

from roost.approvals.models import PendingCall
from roost.bots.models import Bot
from roost.constants import APPROVAL_TITLE_MAX_CHARS
from roost.desk import ClaudeInternetOff, ClaudeNotConnected, Desk, DeskUnavailable, TooManyJobs
from roost.programs.internet import WorkspaceInternet
from roost.programs.jobs import TOO_MANY_TEXT
from roost.programs.marks import WorkspaceMarks
from roost.programs.tools import CAP_TEXT, ProgramLimits
from roost.programs.wrap import UNAVAILABLE_TEXT
from roost.talk.domain_tools import RecordContext
from roost.talk.outcome import ToolOutcome
from roost.technician import texts
from roost.technician.constants import (
    CLAUDE_FOLDER_RE, CLAUDE_TASK_MAX_CHARS, CLAUDE_WHY_MAX_CHARS, TECHNICIAN_TOOLS,
)

_CONNECT, _START, _STATUS, _SIGN_OUT = "connect_claude_code", "claude_code", "claude_code_status", "sign_out_claude_code"
_ACTIVITY = {_CONNECT: "connecting Claude Code", _START: "giving Claude Code a job",
             _STATUS: "checking Claude Code", _SIGN_OUT: "signing out Claude Code"}
_FLOOR = "claude_code"
_TOPIC = "programs"


class _Bots(Protocol):
    async def get(self, user_id: str, bot_id: str) -> Bot | None: ...


class _Connect(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    why: StrictStr = Field(min_length=1, max_length=CLAUDE_WHY_MAX_CHARS)


class _Start(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    task: StrictStr = Field(min_length=1, max_length=CLAUDE_TASK_MAX_CHARS)
    folder: StrictStr

    @field_validator("task")
    @classmethod
    def _has_words(cls, task: str) -> str:
        if not task.strip():
            raise ValueError("the task is empty")
        return task

    @field_validator("folder")
    @classmethod
    def _plain_folder(cls, folder: str) -> str:
        # The keeper's own rule (Task 3): no "..", no absolute path, no part that starts with a dot.
        if not CLAUDE_FOLDER_RE.fullmatch(folder):
            raise ValueError("the folder must be a plain path inside the workspace")
        return folder


def _start_args(arguments: Mapping[str, Any]) -> _Start | str:
    try:
        return _Start.model_validate(arguments)
    except ValidationError:
        return texts.BAD_ARGS_TEXT


def _cap(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= APPROVAL_TITLE_MAX_CHARS else flat[: APPROVAL_TITLE_MAX_CHARS - 1] + "…"


def status_text(state: Mapping[str, Any], bot_id: str) -> str:
    """The keeper's answer in fixed words. Only ``installed`` and ``signed_in``, each only when exactly ``True``,
    are read; anything else in the answer never reaches the bot."""
    if state.get("installed") is not True:
        return texts.NOT_CONNECTED_TEXT
    if state.get("signed_in") is not True:
        return texts.NOT_SIGNED_IN_TEXT.format(bot_id=bot_id)
    return texts.READY_TEXT


class TechnicianTools:
    names: frozenset[str] = TECHNICIAN_TOOLS

    def __init__(self, bots: _Bots, desks: Callable[..., Desk], internet: WorkspaceInternet,
                 limits: ProgramLimits, marks: WorkspaceMarks | None = None) -> None:
        self._bots, self._desks, self._internet = bots, desks, internet
        self._limits, self._marks = limits, marks

    def activity(self, name: str) -> str:
        return _ACTIVITY.get(name, _ACTIVITY[_STATUS])

    async def run(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        if name in (_CONNECT, _SIGN_OUT):
            return ToolOutcome(texts.ASK_ONLY)
        if name == _START:
            args = _start_args(arguments)
            if isinstance(args, str):
                return ToolOutcome(args)
            if ctx.run_id is None and not self._limits.take(f"bot:{ctx.bot_id}"):
                return ToolOutcome(CAP_TEXT)     # with a run id, execute counts it
        return await self.execute(name, arguments, ctx)

    async def prepare(self, name: str, arguments: dict[str, Any], ctx: RecordContext) -> PendingCall | str:
        """The card's step: the checked call, so the card shows exactly what Allow runs."""
        bot = await self._bots.get(ctx.user_id, ctx.bot_id)
        if bot is None:
            return texts.NOT_YOURS_TEXT
        if name == _CONNECT:
            try:
                why = _Connect.model_validate(arguments).why
            except ValidationError:
                return texts.BAD_WHY_TEXT.format(limit=CLAUDE_WHY_MAX_CHARS)
            return self._card(_CONNECT, {"why": why}, texts.CONNECT_TITLE, texts.CONNECT_DETAIL, bot, ctx)
        if name == _SIGN_OUT:
            return self._card(_SIGN_OUT, {}, texts.SIGN_OUT_TITLE, texts.SIGN_OUT_DETAIL, bot, ctx)
        args = _start_args(arguments)
        if isinstance(args, str):
            return args
        title = texts.START_TITLE.format(folder=args.folder, task=args.task)
        return PendingCall(tool=_START, arguments=args.model_dump(), topic=_TOPIC, title=_cap(title),
                           tainted_basis=ctx.tainted)

    @staticmethod
    def _card(name: str, arguments: dict[str, Any], title: str, detail: str, bot: Bot,
              ctx: RecordContext) -> PendingCall:
        return PendingCall(tool=name, arguments=arguments, topic=_TOPIC, title=_cap(title.format(bot=bot.name)),
                           detail=detail.format(bot=bot.name), floor=_FLOOR, tainted_basis=ctx.tainted)

    async def execute(self, name: str, resolved: dict[str, Any], ctx: RecordContext) -> ToolOutcome:
        """A card's stored call after the owner's Allow (and claude_code_status / a clean claude_code from ``run``).
        The bot is looked up again: another user's bot gets nothing. A job started inside a run (``ctx.run_id``: from
        ``run`` or the owner-chat reviewer) counts toward the run's cap; a card's Yes has no run id and is not counted."""
        if name == _START and ctx.run_id is not None and not self._limits.take(ctx.run_id):
            return ToolOutcome(CAP_TEXT, failed=True)
        bot = await self._bots.get(ctx.user_id, ctx.bot_id)
        if bot is None:
            return ToolOutcome(texts.NOT_YOURS_TEXT, failed=True)
        try:
            return await self._do(name, resolved, bot, ctx)
        except DeskUnavailable:
            return ToolOutcome(UNAVAILABLE_TEXT, failed=True)

    async def _do(self, name: str, resolved: dict[str, Any], bot: Bot, ctx: RecordContext) -> ToolOutcome:
        desk = self._desks(bot.id, bot.computer)
        if name == _CONNECT:
            return await self._connect(desk, bot, ctx)
        if name == _SIGN_OUT:
            async with self._limits.lock(bot.id):
                await desk.claude_sign_out()
            return ToolOutcome(texts.SIGNED_OUT_TEXT)
        if name == _STATUS:
            return ToolOutcome(status_text(await desk.claude_status(), bot.id))
        args = _start_args(resolved)
        if isinstance(args, str):
            return ToolOutcome(args, failed=True)
        return await self._start(desk, args, ctx)

    async def _connect(self, desk: Desk, bot: Bot, ctx: RecordContext) -> ToolOutcome:
        """Internet on (only when it is off), then the install. A box that lost its internet (a keeper restart, say)
        is switched on once more and the install tried again."""
        if not bot.workspace_internet:
            await self._internet.switch(ctx.user_id, bot, True)
        try:
            state = await self._install(desk, bot)
        except ClaudeInternetOff:
            await self._internet.switch(ctx.user_id, bot, True)
            try:
                state = await self._install(desk, bot)
            except ClaudeInternetOff:
                return ToolOutcome(texts.INTERNET_FAILED_TEXT, failed=True)
        if state.get("installed") is not True:
            return ToolOutcome(texts.INSTALL_FAILED_TEXT, failed=True)
        if state.get("signed_in") is True:
            return ToolOutcome(texts.ALREADY_SIGNED_IN_TEXT)
        return ToolOutcome(texts.CONNECTED_TEXT.format(bot_id=bot.id))

    async def _install(self, desk: Desk, bot: Bot) -> Mapping[str, Any]:
        async with self._limits.lock(bot.id):
            return await desk.claude_connect()

    async def _start(self, desk: Desk, args: _Start, ctx: RecordContext) -> ToolOutcome:
        async with self._limits.lock(ctx.bot_id):
            if ctx.tainted and self._marks is not None:
                await self._marks.note(ctx.user_id, ctx.bot_id)   # outside content may be steering the code
            try:
                job = await desk.claude_start(args.folder, args.task)
            except ClaudeNotConnected:
                return ToolOutcome(texts.NOT_CONNECTED_TEXT)
            except TooManyJobs:
                return ToolOutcome(TOO_MANY_TEXT)
        return ToolOutcome(texts.STARTED_TEXT.format(job_id=job.get("id"), folder=args.folder))
