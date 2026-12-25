"""The keeper's Technician box (docs/plans/2026-11-18-roost-technician.md, Task 2): a per-bot volume holds Claude
Code's home at /claude, Claude Code runs as the box's own ``coder`` user, jobs and the clean-up after every command
are per Linux user, and a Claude key never leaves the keeper in a command's output or a job's log. A fake docker
runner records every argv; nothing here touches Docker."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from roost.config import RoostConfig
from roost.keeper.technician import (
    CLAUDE_BIN,
    TechnicianVolumes,
    VolumeCheckFailed,
    auth_status_argv,
    claude_job_command,
    coder_prefix,
    create_volume_argv,
    inspect_volume_argv,
    install_argv,
    login_argv,
    remove_volume_argv,
    share_folder_argv,
    task_file_paths,
    volume_mount_argv,
    volume_name,
    write_file_argv,
)
from roost.keeper.workspaces import WorkspaceManager, WorkspaceStartError, _build_run_argv, _RunOutcome

_BOT = "88888888-8888-4888-8888-888888888888"
_C = f"roost-desk-{_BOT}"
_VOLUME = f"roost-claude-{_BOT}"
_CODER = ["docker", "exec", "--user", "10002:10001", "--workdir", "/workspace",
          "--env", "HOME=/claude/home",
          "--env", "PATH=/claude/home/.local/bin:/usr/local/bin:/usr/bin:/bin",
          "--env", "ROOST_JOBS_DIR=/claude/jobs", _C]
_KEY = "token sk-ant-oat01-AbCdEf123456"
_HIDDEN = "token [a Claude key, hidden]"


def _out(stdout: bytes = b"", code: int = 0, stderr: bytes = b"") -> _RunOutcome:
    return _RunOutcome(returncode=code, stdout=stdout, stderr=stderr, timed_out=False)


class _Docker:
    """Answers by argv: the volume exists or not, a job starts in session 500 + n, status prints ``status``."""

    def __init__(self, volume: bool = True) -> None:
        self.calls: list[list[str]] = []
        self.volume: bool | None = volume         # None: Docker gives an unclear answer (daemon hiccup)
        self.reap_codes: list[int] = []
        self.output = b""
        self.errors = b""
        self.status = {"running": True, "exit_code": None, "log": ""}

    async def __call__(self, argv, timeout_s):
        argv = list(argv)
        self.calls.append(argv)
        if argv[:3] == ["docker", "volume", "inspect"]:
            if self.volume is None:
                return _out(code=1, stderr=b"Cannot connect to the Docker daemon")
            return _out() if self.volume else _out(code=1, stderr=b"Error: No such volume: x")
        if "roost-job" in argv:
            return self._job(argv[argv.index("roost-job") + 1])
        return _out(self.output, stderr=self.errors)

    def _job(self, verb: str) -> _RunOutcome:
        if verb == "start":
            return _out(f"{500 + len(self.calls)}\n".encode())
        if verb == "status":
            return _out(json.dumps(self.status).encode())
        if verb == "reap":
            return _out(code=self.reap_codes.pop(0) if self.reap_codes else 0)
        return _out()

    def reaps(self) -> list[list[str]]:
        return [call for call in self.calls if "roost-job" in call and "reap" in call]


@pytest.fixture
def config(tmp_path: Path) -> RoostConfig:
    return RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "d", desks_dir=tmp_path / "k",
                       keeper_secret="k" * 32)


def test_volume_and_coder_argvs():
    assert volume_name(_BOT) == _VOLUME
    assert volume_mount_argv(_BOT) == ["--mount", f"type=volume,src={_VOLUME},dst=/claude"]
    assert coder_prefix(_BOT) == _CODER
    assert coder_prefix(_BOT, "/workspace/app")[5] == "/workspace/app"
    assert auth_status_argv(_BOT) == [*_CODER, "/claude/home/.local/bin/claude", "auth", "status"]
    assert login_argv(_BOT) == ["docker", "exec", "-it", "--user", "10002:10001", "--env", "HOME=/claude/home",
                                _C, "sh", "-c",
                                'cut -d" " -f6 /proc/$$/stat > /claude/home/.roost-login-sid; '
                                f"exec {CLAUDE_BIN} auth login"]
    assert create_volume_argv(_BOT) == ["docker", "volume", "create", "--label", f"app.roost.bot={_BOT}", _VOLUME]
    assert inspect_volume_argv(_BOT) == ["docker", "volume", "inspect", _VOLUME]
    assert remove_volume_argv(_BOT) == ["docker", "volume", "rm", "-f", _VOLUME]
    assert install_argv(_BOT) == [*_CODER, "bash", "-c", "curl -fsSL https://claude.ai/install.sh | bash -s 2.1.321"]


def test_share_folder_passes_the_folder_as_an_argument():
    argv = share_folder_argv(_BOT, "site/app")
    assert argv[:4] == ["docker", "exec", "--user", "10001:10001"]
    # Final fix C2: only what the bot's own user owns is touched, so a coder job's files never make it fail.
    assert argv[argv.index(_C) + 1:] == ["sh", "-c",
                                         'mkdir -p -- "$1" && find "$1" -user 10001 ! -type l -exec chmod g+rwX {} +',
                                         "share", "/workspace/site/app"]
    assert [part for part in argv if "site/app" in part] == ["/workspace/site/app"]


@pytest.mark.parametrize("folder", ["../etc", "/etc", ".hidden", "a/../../b", "a/.git", "", "a b"])
def test_share_folder_refuses_a_folder_outside_the_workspace(folder):
    with pytest.raises(ValueError):
        share_folder_argv(_BOT, folder)


def test_the_claude_job_command_splices_only_the_job_id():
    # Final fixes C1a (git hooks and fsmonitor off, only coder's own settings) and C1c (the real folder must be
    # inside /workspace, or exit 64).
    assert claude_job_command("j7") == (
        "umask 0002; export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null "
        "GIT_CONFIG_KEY_1=core.fsmonitor GIT_CONFIG_VALUE_1=false; "
        'cd -- "$(cat /claude/tasks/j7.dir)" && case "$(pwd -P)" in /workspace/*) ;; *) exit 64 ;; esac && '
        "exec claude -p --setting-sources user --output-format stream-json --verbose "
        '--permission-mode acceptEdits --allowedTools "Bash Edit Write Read Glob Grep WebFetch WebSearch" < '
        "/claude/tasks/j7.md")
    for bad in ("j", "7", "j1; rm -rf /", "j1234567", "J1"):
        with pytest.raises(ValueError):
            claude_job_command(bad)


async def test_the_volume_check_is_cached_until_forgotten():
    docker = _Docker()
    volumes = TechnicianVolumes(docker)
    assert await volumes.exists(_BOT) and await volumes.exists(_BOT)
    assert docker.calls == [["docker", "volume", "inspect", _VOLUME]]
    volumes.forget(_BOT)
    docker.volume = False
    assert await volumes.exists(_BOT) is False
    assert len(docker.calls) == 2


async def test_an_unclear_volume_answer_is_an_error_and_asked_again():
    docker = _Docker(volume=None)
    volumes = TechnicianVolumes(docker)
    for _ in range(2):
        with pytest.raises(VolumeCheckFailed):
            await volumes.exists(_BOT)
    assert len(docker.calls) == 2


async def test_a_timed_out_volume_check_is_an_error():
    async def slow(argv, timeout_s):
        return _RunOutcome(returncode=-1, stdout=b"", stderr=b"", timed_out=True)

    with pytest.raises(VolumeCheckFailed):
        await TechnicianVolumes(slow).exists(_BOT)


async def test_an_unclear_volume_answer_never_runs_the_box_without_its_volume(config):
    docker = _Docker(volume=None)
    manager = WorkspaceManager(config, runner=docker)
    with pytest.raises(WorkspaceStartError):
        await manager.start(_BOT)
    assert not any(call[:2] == ["docker", "run"] for call in docker.calls)
    assert manager.status(_BOT) == "absent"


async def test_an_unclear_volume_answer_still_reaps_the_coder(config):
    docker = _Docker()
    manager = WorkspaceManager(config, runner=docker)
    job_id = manager.jobs.reserve_id(_BOT)
    coder_job = await manager.jobs.start(_BOT, claude_job_command(job_id), user="coder", job_id=job_id)
    manager.volumes.forget(_BOT)
    docker.volume = None
    await manager.exec(_BOT, ["true"], 10)
    desk_reap, coder_reap = docker.reaps()
    assert desk_reap[:4] == ["docker", "exec", "--user", "10001:10001"]
    assert coder_reap == [*_CODER, "roost-job", "reap", str(coder_job.sid)]


async def test_a_technician_box_is_run_with_the_claude_volume(config):
    plain = _build_run_argv(config, _BOT)
    boxed = _build_run_argv(config, _BOT, claude_volume=True)
    assert "app.roost.spec=8" in plain and "app.roost.spec=8" in boxed
    assert "--mount" in plain and f"type=volume,src={_VOLUME},dst=/claude" not in plain
    assert boxed[-3:] == [*volume_mount_argv(_BOT), "roost-workspace:dev"]
    assert [*boxed[:-3], boxed[-1]] == plain       # the mount is the only difference

    for volume in (True, False):
        docker = _Docker(volume=volume)
        await WorkspaceManager(config, runner=docker).start(_BOT)
        run = next(call for call in docker.calls if call[:2] == ["docker", "run"])
        assert (run[-3:-1] == volume_mount_argv(_BOT)) is volume


async def test_reap_runs_for_each_user_with_its_own_sessions(config):
    docker = _Docker()
    manager = WorkspaceManager(config, runner=docker)
    desk_job = await manager.jobs.start(_BOT, "npm run dev")
    job_id = manager.jobs.reserve_id(_BOT)
    coder_job = await manager.jobs.start(_BOT, claude_job_command(job_id), user="coder", job_id=job_id)
    await manager.exec(_BOT, ["true"], 10)
    desk_reap, coder_reap = docker.reaps()
    assert desk_reap[:4] == ["docker", "exec", "--user", "10001:10001"]
    assert desk_reap[desk_reap.index(_C) + 1:] == ["roost-job", "reap", str(desk_job.sid)]
    assert coder_reap == [*_CODER, "roost-job", "reap", str(coder_job.sid)]


async def test_a_plain_box_reaps_only_the_bots_own_user(config):
    docker = _Docker(volume=False)
    manager = WorkspaceManager(config, runner=docker)
    await manager.exec(_BOT, ["true"], 10)
    (reap,) = docker.reaps()
    assert reap[:4] == ["docker", "exec", "--user", "10001:10001"]


async def test_a_recreated_technician_box_mounts_the_volume_again(config):
    docker = _Docker()
    manager = WorkspaceManager(config, runner=docker)
    await manager.start(_BOT)
    docker.calls.clear()
    docker.reap_codes = [0, 3]                      # the bot's own user is clean; a coder stray survived
    await manager.exec(_BOT, ["true"], 10)
    rm = docker.calls.index(["docker", "rm", "-f", _C])
    run = docker.calls[rm + 1]
    assert run[:2] == ["docker", "run"] and run[-3:-1] == volume_mount_argv(_BOT)
    assert not any(call[:3] == ["docker", "volume", "rm"] for call in docker.calls)
    assert manager.status(_BOT) == "running"


async def test_an_outdated_technician_box_is_made_again_with_the_volume(config):
    docker = _Docker()
    manager = WorkspaceManager(config, runner=docker)

    async def listing(argv, timeout_s):
        return _out(f"{_C}\trunning\t\t4\n".encode())

    manager._run = listing
    await manager.reconcile()
    manager._run = docker
    await manager.start(_BOT)
    assert docker.calls[0] == ["docker", "rm", "-f", _C]
    run = next(call for call in docker.calls if call[:2] == ["docker", "run"])
    assert "app.roost.spec=8" in run and run[-3:-1] == volume_mount_argv(_BOT)
    assert not any(call[:3] == ["docker", "volume", "rm"] for call in docker.calls)


async def test_exec_output_and_job_logs_are_redacted(config):
    docker = _Docker()
    docker.output = _KEY.encode()
    manager = WorkspaceManager(config, runner=docker)
    docker.errors = b"warn oat01-AbCdEf123456"
    result = await manager.exec(_BOT, ["cat", "x"], 10)
    assert result.stdout == _HIDDEN
    assert result.stderr == "warn [a Claude key, hidden]"
    await manager.jobs.start(_BOT, "claude", user="coder")
    docker.status = {"running": True, "exit_code": None, "log": _KEY}
    (state,) = await manager.jobs.status(_BOT)
    assert state.log == _HIDDEN


async def test_a_coder_job_uses_the_coder_prefix_for_start_status_and_stop(config):
    docker = _Docker()
    manager = WorkspaceManager(config, runner=docker)
    job_id = manager.jobs.reserve_id(_BOT)
    assert job_id == "j1"
    job = await manager.jobs.start(_BOT, claude_job_command(job_id), user="coder", job_id=job_id)
    assert (job.id, job.user) == ("j1", "coder")
    await manager.jobs.status(_BOT, "j1")
    await manager.jobs.stop(_BOT, "j1")
    start, status, stop = (call for call in docker.calls if "roost-job" in call)
    assert start == [*_CODER, "roost-job", "start", "j1", claude_job_command("j1")]
    assert status == [*_CODER, "roost-job", "status", "j1", str(job.sid), "64000"]    # final fix I2
    assert stop == [*_CODER, "roost-job", "stop", str(job.sid)]
    assert manager.jobs.kept_sessions(_BOT, "coder") == ()


async def test_a_new_job_after_a_reserved_id_takes_the_next_number(config):
    manager = WorkspaceManager(config, runner=_Docker())
    assert manager.jobs.reserve_id(_BOT) == "j1"
    job = await manager.jobs.start(_BOT, "make")
    assert (job.id, job.user) == ("j2", "desk")
    with pytest.raises(ValueError):
        await manager.jobs.start(_BOT, "make", job_id="j1; rm")


async def test_a_job_id_must_be_reserved_and_not_live(config):
    manager = WorkspaceManager(config, runner=_Docker())
    with pytest.raises(ValueError):
        await manager.jobs.start(_BOT, "claude", user="coder", job_id="j1")      # never reserved
    job_id = manager.jobs.reserve_id(_BOT)
    await manager.jobs.start(_BOT, claude_job_command(job_id), user="coder", job_id=job_id)
    with pytest.raises(ValueError):
        await manager.jobs.start(_BOT, "claude", user="coder", job_id=job_id)    # already live
    with pytest.raises(ValueError):
        await manager.jobs.start(_BOT, "claude", user="coder", job_id="j2")      # above the counter


def test_a_task_file_is_written_from_stdin_as_coder():
    argv = write_file_argv(_BOT, "/claude/tasks/j3.md")
    assert argv[:5] == ["docker", "exec", "-i", "--user", "10002:10001"]
    assert argv[argv.index(_C) + 1:] == ["sh", "-c", 'mkdir -p /claude/tasks && cat > "$1"', "write",
                                         "/claude/tasks/j3.md"]
    assert task_file_paths("j3") == ("/claude/tasks/j3.md", "/claude/tasks/j3.dir")


@pytest.mark.parametrize("path", ["/claude/tasks/j3.sh", "/claude/tasks/../home/x.md", "/etc/passwd",
                                  "/claude/tasks/j3.md\n"])
def test_only_a_task_file_can_be_written(path):
    with pytest.raises(ValueError):
        write_file_argv(_BOT, path)


def test_task_file_paths_take_only_a_job_id():
    with pytest.raises(ValueError):
        task_file_paths("../x")


async def test_a_bot_job_status_keeps_the_short_tail(config):
    docker = _Docker()
    manager = WorkspaceManager(config, runner=docker)
    job = await manager.jobs.start(_BOT, "npm run dev")
    await manager.jobs.status(_BOT, job.id)
    status = next(call for call in docker.calls if "roost-job" in call and "status" in call)
    assert status[status.index(_C) + 1:] == ["roost-job", "status", job.id, str(job.sid)]
