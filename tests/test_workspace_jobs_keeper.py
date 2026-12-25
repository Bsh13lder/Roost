"""Workspace 2 (owner, 2026-11-15): the keeper's background jobs in a bot's workspace, with a fake docker runner.

The clean-up after every command kills everything outside the keeper's job sessions (``roost-job reap``), and a
container where anything else survived is made again, as before."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from roost.config import RoostConfig
from roost.constants import WORKSPACE_JOB_MAX_HOURS, WORKSPACE_JOBS_MAX
from roost.keeper.technician import TechnicianVolumes
from roost.keeper.workspace_jobs import JobLimitReached, NoSuchJob
from roost.keeper.workspaces import WorkspaceManager, _RunOutcome

_BOT = "88888888-8888-4888-8888-888888888888"
_C = f"roost-desk-{_BOT}"
_EXEC = ["docker", "exec", "--user", "10001:10001", "--workdir", "/workspace"]


async def _no_claude_volume(argv, timeout_s):
    return _RunOutcome(returncode=1, stdout=b"", stderr=b"Error: No such volume", timed_out=False)


def _plain_box() -> TechnicianVolumes:
    """Docker says the bot has no Claude volume: a plain workspace, not a Technician's box (Task 2)."""
    return TechnicianVolumes(_no_claude_volume)


def _ok(stdout: bytes = b"", code: int = 0) -> _RunOutcome:
    return _RunOutcome(returncode=code, stdout=stdout, stderr=b"", timed_out=False)


class _Runner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.replies: list[_RunOutcome] = []

    async def __call__(self, argv, timeout_s):
        self.calls.append(list(argv))
        return self.replies.pop(0) if self.replies else _ok()


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def rig(tmp_path: Path):
    config = RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "d", desks_dir=tmp_path / "k",
                         keeper_secret="k" * 32)
    runner, clock = _Runner(), _Clock()
    return WorkspaceManager(config, runner=runner, clock=clock, volumes=_plain_box()), runner, clock


def _tool_args(argv: list[str]) -> list[str]:
    """What follows the container name in a ``docker exec`` (the env flags vary)."""
    return argv[argv.index(_C) + 1:]


async def test_start_job_runs_roost_job_start_and_keeps_its_session(rig):
    manager, runner, _ = rig
    runner.replies = [_ok(b"4242\n")]
    job = await manager.jobs.start(_BOT, "npm run dev")
    assert job.id == "j1" and job.sid == 4242 and job.command == "npm run dev"
    assert runner.calls[0][:len(_EXEC)] == _EXEC
    assert "HOME=/workspace/.home" in runner.calls[0]
    assert _tool_args(runner.calls[0]) == ["roost-job", "start", "j1", "npm run dev"]


async def test_the_clean_up_after_a_command_spares_the_job_sessions(rig):
    manager, runner, _ = rig
    runner.replies = [_ok(b"4242\n")]
    await manager.jobs.start(_BOT, "python3 -m http.server 8000")
    runner.calls.clear()
    await manager.exec(_BOT, ["/bin/sh", "-c", "curl -s localhost:8000"], 30)
    assert _tool_args(runner.calls[1]) == ["roost-job", "reap", "4242"]
    assert len(runner.calls) == 2                       # exit 0: nothing stray survived, no remake


async def test_a_stray_that_survives_the_clean_up_remakes_the_container_and_forgets_the_jobs(rig):
    manager, runner, _ = rig
    runner.replies = [_ok(b"4242\n")]
    await manager.jobs.start(_BOT, "sleep 999")
    runner.replies = [_ok(), _ok(code=3), _ok(), _ok()]  # exec, reap: leftovers, rm -f, run
    await manager.exec(_BOT, ["/bin/sh", "-c", "true"], 30)
    assert runner.calls[-2] == ["docker", "rm", "-f", _C]
    assert await manager.jobs.status(_BOT) == ()


async def test_at_most_three_jobs_run_at_once(rig):
    manager, runner, _ = rig
    running = _ok(json.dumps({"running": True, "exit_code": None, "log": ""}).encode())
    for n in range(WORKSPACE_JOBS_MAX):                 # each start first asks how the earlier jobs are
        runner.replies = [running] * n + [_ok(f"{100 + n}\n".encode())]
        await manager.jobs.start(_BOT, f"job {n}")
    runner.replies = [running] * WORKSPACE_JOBS_MAX
    with pytest.raises(JobLimitReached):
        await manager.jobs.start(_BOT, "one more")


async def test_status_reads_the_job_and_a_finished_one_frees_its_place(rig):
    manager, runner, _ = rig
    runner.replies = [_ok(b"77\n")]
    await manager.jobs.start(_BOT, "make test")
    runner.replies = [_ok(json.dumps({"running": False, "exit_code": 0, "log": "4 passed"}).encode())]
    (state,) = await manager.jobs.status(_BOT, "j1")
    assert (state.job.id, state.running, state.exit_code, state.log) == ("j1", False, 0, "4 passed")
    assert _tool_args(runner.calls[-1]) == ["roost-job", "status", "j1", "77"]
    runner.calls.clear()
    await manager.exec(_BOT, ["/bin/sh", "-c", "true"], 30)
    assert _tool_args(runner.calls[1]) == ["roost-job", "reap"]     # a finished job is no longer kept


async def test_stop_kills_the_session_and_an_unknown_job_is_refused(rig):
    manager, runner, _ = rig
    runner.replies = [_ok(b"55\n")]
    await manager.jobs.start(_BOT, "node server.js")
    await manager.jobs.stop(_BOT, "j1")
    assert _tool_args(runner.calls[-1]) == ["roost-job", "stop", "55"]
    with pytest.raises(NoSuchJob):
        await manager.jobs.stop(_BOT, "j1")
    with pytest.raises(NoSuchJob):
        await manager.jobs.status(_BOT, "j9")


async def test_a_job_older_than_the_limit_is_not_spared(rig):
    manager, runner, clock = rig
    runner.replies = [_ok(b"66\n")]
    await manager.jobs.start(_BOT, "sleep infinity")
    clock.now += WORKSPACE_JOB_MAX_HOURS * 3600 + 1
    runner.calls.clear()
    await manager.exec(_BOT, ["/bin/sh", "-c", "true"], 30)
    assert _tool_args(runner.calls[1]) == ["roost-job", "reap"]


async def test_a_start_that_prints_no_session_is_an_error(rig):
    manager, runner, _ = rig
    runner.replies = [_ok(b"oops", code=1)]
    with pytest.raises(RuntimeError):
        await manager.jobs.start(_BOT, "x")
