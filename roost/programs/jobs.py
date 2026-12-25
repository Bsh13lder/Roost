"""Background jobs in a bot's own workspace (Workspace 2, owner 2026-11-15,
``docs/plans/2026-11-15-roost-workspace-2.md``): ``start_job`` starts a command that keeps running after the call
(a dev server, a long build or test run), ``job_status`` shows one job or all of them with the end of a log, and
``stop_job`` stops one. The keeper owns the list (``roost/keeper/workspace_jobs.py``); a log is the workspace's
output, so it is escaped and quoted as data like a program's."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from roost.constants import PROGRAM_OUTPUT_TO_MODEL_CHARS, WORKSPACE_JOB_MAX_HOURS, WORKSPACE_JOBS_MAX
from roost.desk import NoSuchJob, TooManyJobs
from roost.programs.args import RunArgs
from roost.programs.wrap import DATA_NOTE, cut_middle, esc
from roost.technician import stream
from roost.technician.constants import CODER_USER

JOB_ID_PATTERN = r"^j[0-9]{1,6}$"

STARTED_TEXT = (
    "Started job {job_id}: `{command}`. It keeps running after this; check it with job_status and stop it with "
    "stop_job."
)
STOPPED_TEXT = "Stopped job {job_id}."
NO_JOBS_TEXT = "No background jobs are running in your workspace."
NO_SUCH_TEXT = "There is no job {job_id} in your workspace. job_status lists them."
TOO_MANY_TEXT = (
    f"Refused: {WORKSPACE_JOBS_MAX} jobs already run in your workspace. Stop one with stop_job first."
)
_LIMIT_NOTE = f"A job still running after {WORKSPACE_JOB_MAX_HOURS} hours is stopped."


class StartJobArgs(RunArgs):
    """A command, checked like run_program's (a timeout means nothing for a job and is ignored)."""


class JobStatusArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    job_id: str | None = Field(default=None, pattern=JOB_ID_PATTERN)


class StopJobArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    job_id: str = Field(pattern=JOB_ID_PATTERN)


def _state(job: dict[str, Any]) -> str:
    if job.get("running"):
        return "running"
    code = job.get("exit_code")
    return f"finished with exit code {code}" if isinstance(code, int) else "stopped"


def _job_text(job: dict[str, Any], with_log: bool) -> str:
    """One job's line, and with ``with_log`` its log quoted as data. A Claude Code job (the keeper's ``user`` is
    ``coder``, Ruling 9: never read from the command) shows its stream-json log as plain steps."""
    coder = job.get("user") == CODER_USER
    named = "(Claude Code)" if coder else f"`{esc(str(job.get('command', '')))}`"
    head = f"Job {esc(str(job.get('id')))} {named}: {_state(job)}."
    if not with_log:
        return head
    raw = str(job.get("log", ""))
    log, cut = cut_middle(stream.summary(raw) if coder else raw, PROGRAM_OUTPUT_TO_MODEL_CHARS)
    note = " The log was cut." if cut else ""
    return f"{head}{note} {DATA_NOTE}\n<job_log>{esc(log)}</job_log>"


async def start(desk: Any, args: StartJobArgs) -> str:
    try:
        job = await desk.start_job(args.command)
    except TooManyJobs:
        return TOO_MANY_TEXT
    return STARTED_TEXT.format(job_id=job["id"], command=esc(args.command))


async def status(desk: Any, args: JobStatusArgs) -> str:
    try:
        jobs = await desk.job_status(args.job_id)
    except NoSuchJob:
        return NO_SUCH_TEXT.format(job_id=args.job_id)
    if not jobs:
        return NO_JOBS_TEXT
    one = args.job_id is not None
    return "\n".join([*(_job_text(job, with_log=one) for job in jobs), _LIMIT_NOTE])


async def stop(desk: Any, args: StopJobArgs) -> str:
    try:
        await desk.stop_job(args.job_id)
    except NoSuchJob:
        return NO_SUCH_TEXT.format(job_id=args.job_id)
    return STOPPED_TEXT.format(job_id=args.job_id)
