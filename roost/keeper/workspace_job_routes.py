"""The keeper's background-job routes for a bot's workspace (Workspace 2, owner 2026-11-15,
``docs/plans/2026-11-15-roost-workspace-2.md``). Signed like every keeper route; reached only through the gateway's
``KeeperClient`` for a bot's ``start_job`` / ``job_status`` / ``stop_job``. The audit keeps the verb and outcome,
never the command or a log."""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.constants import PROGRAM_COMMAND_MAX_CHARS
from roost.keeper.auth import require_signed_body
from roost.keeper.workspace_jobs import JOB_ID_PATTERN, Job, JobLimitReached, JobState, NoSuchJob
from roost.keeper.workspaces import WorkspaceStartError


class _StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    command: str = Field(min_length=1, max_length=PROGRAM_COMMAND_MAX_CHARS)


class _StatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    job_id: str | None = Field(default=None, pattern=JOB_ID_PATTERN)


class _StopBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    job_id: str = Field(pattern=JOB_ID_PATTERN)


def _parse(model: type[BaseModel], body: bytes) -> BaseModel:
    try:
        return model.model_validate_json(body or b"{}")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_input=False, include_url=False)) from exc


def _state_json(state: JobState) -> dict:
    return {"id": state.job.id, "command": state.job.command, "running": state.running,
            "exit_code": state.exit_code, "log": state.log, "user": state.job.user}


def started_json(job: Job, *, running: bool = True) -> dict:
    """A job the keeper just started or stopped. ``user`` (Ruling 9) is how the gateway tells a Claude Code job
    (``coder``) from the bot's own (``desk``), never by reading its command."""
    return {"id": job.id, "command": job.command, "running": running, "exit_code": None, "log": "", "user": job.user}


def job_routes(app: FastAPI, check_id: Callable[[str], None]) -> APIRouter:
    router = APIRouter()

    @router.post("/desks/{bot_id}/workspace/jobs/start")
    async def start_job(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        wanted = _parse(_StartBody, body)
        try:
            await app.state.workspaces.start(bot_id)
            job = await app.state.workspaces.jobs.start(bot_id, wanted.command)
        except JobLimitReached as exc:
            app.state.audit.record("workspace_job_start", bot_id, "too_many")
            raise HTTPException(status_code=409, detail="too_many_jobs") from exc
        except (WorkspaceStartError, RuntimeError) as exc:
            app.state.audit.record("workspace_job_start", bot_id, "error")
            raise HTTPException(status_code=500, detail="the job could not start") from exc
        app.state.audit.record("workspace_job_start", bot_id, "ok")
        return {"job": started_json(job)}

    @router.post("/desks/{bot_id}/workspace/jobs/status")
    async def job_status(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        wanted = _parse(_StatusBody, body)
        try:
            states = await app.state.workspaces.jobs.status(bot_id, wanted.job_id)
        except NoSuchJob as exc:
            raise HTTPException(status_code=404, detail="no_such_job") from exc
        return {"jobs": [_state_json(state) for state in states]}

    @router.post("/desks/{bot_id}/workspace/jobs/stop")
    async def stop_job(bot_id: str, body: bytes = Depends(require_signed_body)):
        check_id(bot_id)
        wanted = _parse(_StopBody, body)
        try:
            job = await app.state.workspaces.jobs.stop(bot_id, wanted.job_id)
        except NoSuchJob as exc:
            raise HTTPException(status_code=404, detail="no_such_job") from exc
        app.state.audit.record("workspace_job_stop", bot_id, "ok")
        return {"job": started_json(job, running=False)}

    return router
