"""The keeper's Technician routes: Claude Code in a bot's own workspace box (docs/plans/2026-11-18-roost-technician.md,
Task 3). Signed like every keeper route and reached only through the gateway's ``KeeperClient``.

- ``connect`` makes the bot's Claude volume, removes its box and runs it again with /claude mounted (the bot's files
  stay in the bind mount), then installs the pinned Claude Code as ``coder``. The box needs Internet in the
  workspace (409 ``internet_off``; the gateway turns it on first).
- ``status`` answers two booleans and nothing else: ``installed`` (the volume exists and ``claude --version`` runs)
  and ``signed_in`` (``claude auth status`` prints JSON whose ``loggedIn`` is true). The rest of that output, an
  email or an organisation, never leaves ``_logged_in``.
- ``start`` shares the folder with ``coder``, writes the task and the folder into the volume on **stdin only**, and
  runs Claude Code as a ``coder`` job under a reserved id (409 ``not_connected`` without the volume).
- ``sign-out`` stops every ``coder`` job, removes the box and then the volume, which holds Claude Code's sign-in.
  A bot with no volume has nothing to sign out of: the route answers at once and touches nothing (final fix M4).

The audit keeps the verb and outcome only: never the task, the folder or any output."""

from __future__ import annotations

import contextlib
import json
from typing import Any, Callable

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from roost.constants import WORKSPACE_JOB_CALL_TIMEOUT_S
from roost.keeper.auth import require_signed_body
from roost.keeper.computer_input import run_input
from roost.keeper.technician import (
    CLAUDE_INSTALL_TIMEOUT_S,
    CLAUDE_TASK_MAX_CHARS,
    FOLDER_RE,
    VolumeCheckFailed,
    auth_status_argv,
    claude_job_command,
    install_argv,
    share_folder_argv,
    task_file_paths,
    version_argv,
    write_file_argv,
)
from roost.keeper.workspace_job_routes import started_json
from roost.keeper.workspace_jobs import JobLimitReached, NoSuchJob
from roost.keeper.workspace_prefix import WORKDIR
from roost.keeper.workspaces import WorkspaceManager, WorkspaceRemoveError

_WRITE_TIMEOUT_S = 10.0
_BAD_FOLDER = "the folder must be a plain path inside the workspace"
_NOT_SIGNED_IN = {"installed": False, "signed_in": False}


class _EmptyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    folder: str
    task: str = Field(min_length=1, max_length=CLAUDE_TASK_MAX_CHARS)

    @field_validator("folder")
    @classmethod
    def _plain_folder(cls, folder: str) -> str:
        # Checked here, not with Field(pattern=...): pydantic's regex engine has no look-ahead.
        if not FOLDER_RE.fullmatch(folder):
            raise ValueError(_BAD_FOLDER)
        return folder


def _parse(model: type[BaseModel], body: bytes) -> Any:
    try:
        return model.model_validate_json(body or b"{}")
    except ValidationError as exc:
        # include_input=False: a refused task or folder is never echoed back.
        raise HTTPException(status_code=422, detail=exc.errors(include_input=False, include_url=False,
                                                               include_context=False)) from exc


def _done(outcome: Any) -> bool:
    return outcome.returncode == 0 and not outcome.timed_out


def _logged_in(outcome: Any) -> bool:
    """Only ``loggedIn is True`` is read from ``claude auth status``; everything else in it is dropped here."""
    try:
        data = json.loads(outcome.stdout.decode("utf-8", errors="replace"))
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("loggedIn") is True


async def _claude_state(workspaces: WorkspaceManager, bot_id: str) -> dict[str, bool]:
    """Call with ``workspaces.lock(bot_id)`` held: no clean-up may reap ``coder`` mid-check."""
    if not await workspaces.volumes.exists(bot_id):
        return _NOT_SIGNED_IN
    await workspaces.start(bot_id)
    if not _done(await workspaces.runner(version_argv(bot_id), WORKSPACE_JOB_CALL_TIMEOUT_S)):
        return _NOT_SIGNED_IN
    auth = await workspaces.runner(auth_status_argv(bot_id), WORKSPACE_JOB_CALL_TIMEOUT_S)
    return {"installed": True, "signed_in": _logged_in(auth)}


async def _connect(workspaces: WorkspaceManager, bot_id: str) -> tuple[dict[str, bool], bool]:
    """The state and whether the installer worked. One lock from the volume to the check: a bot's command can't
    reap the installer or remake the box mid-install, and the volume cache is forgotten inside it."""
    async with workspaces.lock(bot_id):
        await workspaces.create_claude_volume(bot_id)
        await workspaces.remove(bot_id)              # only the box: its files stay in the bind mount
        await workspaces.start(bot_id)               # run again, now with /claude
        installed = _done(await workspaces.runner(install_argv(bot_id), CLAUDE_INSTALL_TIMEOUT_S))
        return await _claude_state(workspaces, bot_id), installed


async def _write_task(app: FastAPI, bot_id: str, job_id: str, folder: str, task: str) -> None:
    """The task and its folder go into the volume as ``coder``, each on stdin; neither is ever in an argv."""
    for path, text in zip(task_file_paths(job_id), (task, f"{WORKDIR}/{folder}")):
        outcome = await app.state.claude_writer(write_file_argv(bot_id, path), text.encode("utf-8"),
                                                _WRITE_TIMEOUT_S)
        if not _done(outcome):
            raise RuntimeError("the task could not be written into the box")


async def _start(app: FastAPI, bot_id: str, wanted: _StartBody) -> Any:
    workspaces: WorkspaceManager = app.state.workspaces
    async with workspaces.lock(bot_id):              # released before jobs.start, which takes it itself
        await workspaces.start(bot_id)
        share = share_folder_argv(bot_id, wanted.folder)
        if not _done(await workspaces.runner(share, WORKSPACE_JOB_CALL_TIMEOUT_S)):
            raise RuntimeError("the folder could not be shared")
        job_id = workspaces.jobs.reserve_id(bot_id)
        await _write_task(app, bot_id, job_id, wanted.folder, wanted.task)
    return await workspaces.jobs.start(bot_id, claude_job_command(job_id), user="coder", job_id=job_id)


async def _sign_out(workspaces: WorkspaceManager, bot_id: str) -> None:
    for job in workspaces.jobs.listed(bot_id, "coder"):
        with contextlib.suppress(NoSuchJob):
            await workspaces.jobs.stop(bot_id, job.id)     # takes the lock itself
    async with workspaces.lock(bot_id):
        await workspaces.remove(bot_id)              # the volume can't go while a container uses it
        await workspaces.remove_claude_volume(bot_id)


def technician_routes(app: FastAPI, check_id: Callable[[str], None]) -> APIRouter:
    router = APIRouter()
    app.state.claude_writer = run_input           # the keeper's stdin runner, as computer input types text

    def fail(action: str, bot_id: str, word: str, status: int, detail: str) -> HTTPException:
        app.state.audit.record(action, bot_id, word)
        return HTTPException(status_code=status, detail=detail)

    @router.post("/desks/{bot_id}/workspace/claude/connect")
    async def connect(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        _parse(_EmptyBody, body)
        if not app.state.workspaces.internet(bot_id):
            raise fail("claude_connect", bot_id, "internet_off", 409, "internet_off")
        try:
            state, installed = await _connect(app.state.workspaces, bot_id)
        except (RuntimeError, OSError) as exc:
            raise fail("claude_connect", bot_id, "error", 500, "Claude Code could not be set up") from exc
        app.state.audit.record("claude_connect", bot_id, "ok" if installed else "error")
        return state

    @router.post("/desks/{bot_id}/workspace/claude/status")
    async def status(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        _parse(_EmptyBody, body)
        try:
            async with app.state.workspaces.lock(bot_id):
                return await _claude_state(app.state.workspaces, bot_id)
        except (RuntimeError, OSError) as exc:
            raise fail("claude_status", bot_id, "error", 500, "Claude Code's state could not be read") from exc

    @router.post("/desks/{bot_id}/workspace/claude/start")
    async def start(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        wanted = _parse(_StartBody, body)
        try:
            connected = await app.state.workspaces.volumes.exists(bot_id)
        except VolumeCheckFailed as exc:
            raise fail("claude_start", bot_id, "error", 500, "Claude Code could not start") from exc
        if not connected:
            raise fail("claude_start", bot_id, "not_connected", 409, "not_connected")
        try:
            job = await _start(app, bot_id, wanted)
        except JobLimitReached as exc:
            raise fail("claude_start", bot_id, "too_many", 409, "too_many_jobs") from exc
        except (RuntimeError, OSError) as exc:
            raise fail("claude_start", bot_id, "error", 500, "Claude Code could not start") from exc
        app.state.audit.record("claude_start", bot_id, "ok")
        return {"job": started_json(job)}

    @router.post("/desks/{bot_id}/workspace/claude/sign-out")
    async def sign_out(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        _parse(_EmptyBody, body)
        try:
            if await app.state.workspaces.volumes.exists(bot_id):
                await _sign_out(app.state.workspaces, bot_id)
        except (WorkspaceRemoveError, VolumeCheckFailed, RuntimeError, OSError) as exc:
            raise fail("claude_sign_out", bot_id, "error", 500, "Claude Code could not be signed out") from exc
        app.state.audit.record("claude_sign_out", bot_id, "ok")
        return {"signed_out": True}

    return router
