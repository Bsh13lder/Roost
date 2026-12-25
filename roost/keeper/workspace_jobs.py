"""A bot's background jobs in its workspace (Workspace 2, owner 2026-11-15,
``docs/plans/2026-11-15-roost-workspace-2.md``).

A job is a command that keeps running after the call that started it (a dev server, a long build). The image's
``roost-job`` starts it in a session of its own and prints that session's id; the keeper keeps the list here, in
memory, and ``WorkspaceManager``'s clean-up after every command spares exactly these sessions. A job that finished
or was stopped leaves the list; so does one older than ``WORKSPACE_JOB_MAX_HOURS``, which the next clean-up kills.
At most ``WORKSPACE_JOBS_MAX`` run at once per bot. Every call is one ``docker exec`` with a fixed argv, never a
shell, under the manager's per-bot lock (a clean-up never races a start).

A Technician's box (docs/plans/2026-11-18-roost-technician.md, Task 2) also runs jobs as its ``coder`` user (Claude
Code): each job keeps its Linux user, every call for it goes through that user's prefix, the clean-up spares each
user's own sessions, and a job's log passes ``redact_secrets`` before it leaves the keeper. A ``coder`` job's status
reads a longer tail of its log, ``CLAUDE_LOG_TAIL_CHARS`` (final fix I2)."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Literal, Sequence

from roost.constants import (
    CLAUDE_LOG_TAIL_CHARS,
    WORKSPACE_JOB_CALL_TIMEOUT_S,
    WORKSPACE_JOB_MAX_HOURS,
    WORKSPACE_JOBS_MAX,
)
from roost.keeper.redact import redact_secrets

Runner = Callable[[Sequence[str], float], Awaitable[Any]]
Prefix = Callable[[str, str], list[str]]   # bot id, user -> the ``docker exec ... <container>`` argv a tool follows
Clock = Callable[[], float]
LockFor = Callable[[str], asyncio.Lock]   # bot id -> the manager's lock for that bot's workspace

_MAX_AGE_S = WORKSPACE_JOB_MAX_HOURS * 3600
_TOOL = "roost-job"
JOB_ID_PATTERN = r"^j[0-9]{1,6}$"
User = Literal["desk", "coder"]


class JobLimitReached(RuntimeError):
    """``WORKSPACE_JOBS_MAX`` jobs already run for this bot."""


class NoSuchJob(LookupError):
    """No job by that id runs for this bot."""


@dataclass(frozen=True)
class Job:
    id: str
    sid: int
    command: str
    started_at: float
    user: User = "desk"


@dataclass(frozen=True)
class JobState:
    job: Job
    running: bool
    exit_code: int | None
    log: str


class WorkspaceJobs:
    def __init__(self, run: Runner, prefix: Prefix, clock: Clock, lock_for: LockFor) -> None:
        self._run = run
        self._lock_for = lock_for
        self._prefix = prefix
        self._clock = clock
        self._jobs: dict[str, tuple[Job, ...]] = {}
        self._counts: dict[str, int] = {}

    def kept_sessions(self, bot_id: str, user: User = "desk") -> tuple[int, ...]:
        """The sessions the clean-up as ``user`` spares: that user's jobs younger than the limit (older ones of
        every user are dropped)."""
        now = self._clock()
        young = tuple(job for job in self._jobs.get(bot_id, ()) if now - job.started_at <= _MAX_AGE_S)
        self._jobs = {**self._jobs, bot_id: young}
        return tuple(job.sid for job in young if job.user == user)

    def reserve_id(self, bot_id: str) -> str:
        """The next ``j<n>`` for this bot, taken now (Task 3 names a Claude Code job's files before it starts)."""
        number = self._counts.get(bot_id, 0) + 1
        self._counts = {**self._counts, bot_id: number}
        return f"j{number}"

    def listed(self, bot_id: str, user: User) -> tuple[Job, ...]:
        """The jobs on the list for ``user`` (Task 3's sign out stops every ``coder`` job)."""
        return tuple(job for job in self._jobs.get(bot_id, ()) if job.user == user)

    def forget(self, bot_id: str) -> None:
        """The container was removed or made again: none of its jobs live any more."""
        self._jobs = {k: v for k, v in self._jobs.items() if k != bot_id}

    async def start(self, bot_id: str, command: str, user: User = "desk", job_id: str | None = None) -> Job:
        """Start ``command`` as ``user`` under a reserved ``job_id``, else a new one."""
        if job_id is not None and not re.fullmatch(JOB_ID_PATTERN, job_id):
            raise ValueError("not a job id")
        async with self._lock_for(bot_id):
            return await self._start(bot_id, command, user, job_id)

    async def _start(self, bot_id: str, command: str, user: User, job_id: str | None) -> Job:
        live = [state for state in await self._states(bot_id, self._jobs.get(bot_id, ())) if state.running]
        if len(live) >= WORKSPACE_JOBS_MAX:
            raise JobLimitReached(f"{WORKSPACE_JOBS_MAX} jobs already run")
        if job_id is not None:
            self._check_reserved(bot_id, job_id)
        job_id = job_id if job_id is not None else self.reserve_id(bot_id)
        outcome = await self._tool(bot_id, user, "start", job_id, command)
        sid = _session_id(outcome)
        job = Job(id=job_id, sid=sid, command=command, started_at=self._clock(), user=user)
        self._jobs = {**self._jobs, bot_id: (*self._jobs.get(bot_id, ()), job)}
        return job

    def _check_reserved(self, bot_id: str, job_id: str) -> None:
        """A given id must have been reserved for this bot and must not name a job that is still on the list."""
        if int(job_id[1:]) > self._counts.get(bot_id, 0):
            raise ValueError("that job id was not reserved")
        if any(job.id == job_id for job in self._jobs.get(bot_id, ())):
            raise ValueError("a job by that id already runs")

    async def status(self, bot_id: str, job_id: str | None = None) -> tuple[JobState, ...]:
        """One job's state (or every job's); a finished job is reported once more and then leaves the list."""
        async with self._lock_for(bot_id):
            jobs = self._jobs.get(bot_id, ())
            chosen = jobs if job_id is None else tuple(job for job in jobs if job.id == job_id)
            if job_id is not None and not chosen:
                raise NoSuchJob(job_id)
            return await self._states(bot_id, chosen)

    async def stop(self, bot_id: str, job_id: str) -> Job:
        async with self._lock_for(bot_id):
            job = next((job for job in self._jobs.get(bot_id, ()) if job.id == job_id), None)
            if job is None:
                raise NoSuchJob(job_id)
            await self._tool(bot_id, job.user, "stop", str(job.sid))
            self._drop(bot_id, job.id)
            return job

    async def _states(self, bot_id: str, jobs: tuple[Job, ...]) -> tuple[JobState, ...]:
        states = tuple([await self._state(bot_id, job) for job in jobs])
        for state in states:
            if not state.running:
                self._drop(bot_id, state.job.id)
        return states

    async def _state(self, bot_id: str, job: Job) -> JobState:
        tail = (str(CLAUDE_LOG_TAIL_CHARS),) if job.user == "coder" else ()
        outcome = await self._tool(bot_id, job.user, "status", job.id, str(job.sid), *tail)
        try:
            data = json.loads(outcome.stdout.decode("utf-8", errors="replace"))
            code = data.get("exit_code")
            log = redact_secrets(str(data.get("log", "")))
            return JobState(job=job, running=bool(data.get("running")),
                            exit_code=code if isinstance(code, int) else None, log=log)
        except (ValueError, AttributeError):
            return JobState(job=job, running=False, exit_code=None, log="")

    def _drop(self, bot_id: str, job_id: str) -> None:
        self._jobs = {**self._jobs, bot_id: tuple(j for j in self._jobs.get(bot_id, ()) if j.id != job_id)}

    async def _tool(self, bot_id: str, user: User, *args: str) -> Any:
        return await self._run([*self._prefix(bot_id, user), _TOOL, *args], WORKSPACE_JOB_CALL_TIMEOUT_S)


def _session_id(outcome: Any) -> int:
    text = outcome.stdout.decode("utf-8", errors="replace").strip()
    if outcome.returncode != 0 or not text.isdigit():
        raise RuntimeError("the job did not start")
    return int(text)

