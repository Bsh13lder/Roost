"""The keeper's Technician routes (docs/plans/2026-11-18-roost-technician.md, Task 3), with fake docker runners.

Connect makes the bot's Claude volume, runs its box again with /claude and installs Claude Code; status says only
whether it is installed and signed in; start writes the task and its folder into the box on stdin and runs Claude
Code as ``coder``; sign out stops its jobs and removes the volume, as retiring the bot does."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from roost.config import RoostConfig
from roost.desk.signing import signed_headers
from roost.keeper.app import create_app
from roost.keeper.browsers import BraveLauncher
from roost.keeper.computers import ComputerManager
from roost.keeper.networks import EgressNetworks
from roost.keeper.technician_routes import _connect
from roost.keeper.workspaces import WorkspaceManager, _RunOutcome

_BOT = "88888888-8888-4888-8888-888888888888"
_SECRET = "k" * 32
_VOLUME = f"roost-claude-{_BOT}"
_C = f"roost-desk-{_BOT}"
_CLAUDE = "/claude/home/.local/bin/claude"
_SECRET_TASK = "Fix the login page; the token is in notes-4711"


def _ok(stdout: bytes = b"", code: int = 0, stderr: bytes = b"") -> _RunOutcome:
    return _RunOutcome(returncode=code, stdout=stdout, stderr=stderr, timed_out=False)


class _Docker:
    """A fake docker that keeps whether the Claude volume exists and answers each kind of call."""

    def __init__(self, volume: bool = False) -> None:
        self.volume = volume
        self.calls: list[tuple[list[str], float]] = []
        self.auth_out = json.dumps({"loggedIn": True, "email": "owner@example.com", "orgId": "o-1"}).encode()

    async def __call__(self, argv, timeout_s):
        argv = list(argv)
        self.calls.append((argv, timeout_s))
        if argv[:3] == ["docker", "volume", "inspect"]:
            return _ok() if self.volume else _ok(code=1, stderr=b"Error: No such volume: " + _VOLUME.encode())
        if argv[:3] == ["docker", "volume", "create"]:
            self.volume = True
        if argv[:3] == ["docker", "volume", "rm"]:
            self.volume = False
        if argv[-2:] == ["auth", "status"]:
            return _ok(self.auth_out)
        if "roost-job" in argv and "start" in argv:
            return _ok(b"4242\n")
        return _ok()

    def argvs(self) -> list[list[str]]:
        return [argv for argv, _ in self.calls]


class _Writer:
    """Stands in for the keeper's stdin runner (``run_input``)."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], bytes | None]] = []

    async def __call__(self, argv, stdin, timeout_s):
        self.calls.append((list(argv), stdin))
        return _ok()


async def _no_docker(argv, timeout_s):
    return _ok()


@pytest.fixture
def config(tmp_path: Path) -> RoostConfig:
    return RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "data", desks_dir=tmp_path / "desks",
                       keeper_secret=_SECRET)


def _rig(config: RoostConfig, volume: bool = False):
    docker, writer = _Docker(volume), _Writer()
    app = create_app(config)
    app.state.launcher = BraveLauncher(config, spawner=lambda *a, **k: 4242)
    app.state.workspaces = WorkspaceManager(config, runner=docker, networks=EgressNetworks(runner=_no_docker))
    app.state.computers = ComputerManager(config, EgressNetworks(runner=_no_docker), runner=_no_docker)
    app.state.claude_writer = writer
    return TestClient(app), app, docker, writer


@pytest.fixture
def audit_lines(config: RoostConfig):
    def read() -> str:
        path = config.database_dir / "keeper-audit.log"
        return path.read_text() if path.exists() else ""
    return read


def _post(client: TestClient, path: str, body: bytes = b"{}"):
    return client.request("POST", path, headers=signed_headers(_SECRET, "POST", path, body), content=body)


def _url(verb: str) -> str:
    return f"/desks/{_BOT}/workspace/claude/{verb}"


def test_connect_creates_the_volume_recreates_the_box_and_installs(config, audit_lines):
    client, app, docker, _ = _rig(config)
    asyncio.run(app.state.workspaces.set_internet(_BOT, True))      # the gateway turns internet on first
    asyncio.run(app.state.workspaces.start(_BOT))                   # an older box, run without /claude
    docker.calls.clear()
    response = _post(client, _url("connect"))
    assert response.status_code == 200
    assert response.json() == {"installed": True, "signed_in": True}
    argvs = docker.argvs()
    create = argvs.index(["docker", "volume", "create", "--label", f"app.roost.bot={_BOT}", _VOLUME])
    remove = argvs.index(["docker", "rm", "-f", _C])
    run = next(i for i, a in enumerate(argvs) if a[:3] == ["docker", "run", "-d"])
    install = next(i for i, a in enumerate(argvs) if a[-2:-1] == ["-c"] and "install.sh" in a[-1])
    assert create < remove < run < install
    assert f"type=volume,src={_VOLUME},dst=/claude" in argvs[run]
    assert docker.calls[install][1] == 300
    assert '"action": "claude_connect"' in audit_lines() and "owner@example.com" not in audit_lines()


def test_connect_refuses_without_internet(config):
    client, _, docker, _ = _rig(config)
    response = _post(client, _url("connect"))
    assert response.status_code == 409 and response.json()["detail"] == "internet_off"
    assert not any(a[:3] == ["docker", "volume", "create"] for a in docker.argvs())


def test_status_returns_only_two_booleans(config, audit_lines):
    client, _, docker, _ = _rig(config, volume=True)
    response = _post(client, _url("status"))
    assert response.status_code == 200
    assert response.json() == {"installed": True, "signed_in": True}
    assert set(response.json()) == {"installed", "signed_in"}
    assert [_CLAUDE, "--version"] == docker.argvs()[-2][-2:]
    assert "owner@example.com" not in response.text and "owner@example.com" not in audit_lines()


@pytest.mark.parametrize("auth_out", [b"not json", b'{"loggedIn": "yes"}', b"[true]", b'{"loggedIn": false}'])
def test_status_is_signed_out_unless_logged_in_is_true(config, auth_out):
    client, _, docker, _ = _rig(config, volume=True)
    docker.auth_out = auth_out
    assert _post(client, _url("status")).json() == {"installed": True, "signed_in": False}


def test_status_without_a_volume_is_not_installed(config):
    client, _, docker, _ = _rig(config)
    assert _post(client, _url("status")).json() == {"installed": False, "signed_in": False}
    assert not any(a[:3] == ["docker", "run", "-d"] for a in docker.argvs())


@pytest.mark.parametrize("folder", ["../x", "/etc", ".claude", "a/../b", ""])
def test_start_refuses_a_bad_folder(config, folder):
    client, _, docker, writer = _rig(config, volume=True)
    body = json.dumps({"folder": folder, "task": "build it"}).encode()
    response = _post(client, _url("start"), body)
    assert response.status_code == 422
    assert writer.calls == [] and docker.calls == []


@pytest.mark.parametrize("body", [{"folder": "site", "task": ""}, {"folder": "site", "task": "x" * 20001},
                                  {"folder": "site"}, {"folder": "site", "task": "x", "extra": 1}])
def test_start_refuses_a_bad_task(config, body):
    client, *_ = _rig(config, volume=True)
    assert _post(client, _url("start"), json.dumps(body).encode()).status_code == 422


def test_start_puts_the_task_on_stdin_only(config, audit_lines):
    client, _, docker, writer = _rig(config, volume=True)
    body = json.dumps({"folder": "site/app", "task": _SECRET_TASK}).encode()
    response = _post(client, _url("start"), body)
    assert response.status_code == 200
    job = response.json()["job"]
    assert job["id"] == "j1" and job["running"] is True and job["exit_code"] is None and job["user"] == "coder"
    every_argv = [*docker.argvs(), *(argv for argv, _ in writer.calls)]
    assert not any(_SECRET_TASK in part for argv in every_argv for part in argv)
    assert not any("site/app" in part for argv, _ in writer.calls for part in argv)
    written = {argv[-1]: stdin for argv, stdin in writer.calls}
    assert written == {"/claude/tasks/j1.md": _SECRET_TASK.encode(), "/claude/tasks/j1.dir": b"/workspace/site/app"}
    for argv, _ in writer.calls:
        assert argv[:4] == ["docker", "exec", "-i", "--user"] and argv[4] == "10002:10001"
        assert argv[-4:-1] == ["-c", 'mkdir -p /claude/tasks && cat > "$1"', "write"]
    share = next(a for a in docker.argvs() if "share" in a)
    assert share[-1] == "/workspace/site/app"
    started = next(a for a in docker.argvs() if "roost-job" in a and "start" in a)
    assert started[3] == "10002:10001" and started[started.index("start") + 1] == "j1"
    assert _SECRET_TASK not in audit_lines() and "site/app" not in audit_lines()


def test_a_second_start_in_the_same_folder_works(config):
    """Final fix C2: the share touches only the bot's own files, so a coder job's files never fail the next one."""
    client, _, docker, _ = _rig(config, volume=True)
    for _ in range(2):
        assert _post(client, _url("start"), b'{"folder": "site", "task": "build it"}').status_code == 200
    shares = [a for a in docker.argvs() if "share" in a]
    assert len(shares) == 2
    assert all(a[-3:] == ['mkdir -p -- "$1" && find "$1" -user 10001 ! -type l -exec chmod g+rwX {} +', "share",
                          "/workspace/site"] for a in shares)


def test_sign_out_of_a_bot_that_never_connected_touches_nothing(config, audit_lines):
    """Final fix M4: no volume, nothing to sign out of; the box stays."""
    client, _, docker, _ = _rig(config, volume=False)
    response = _post(client, _url("sign-out"))
    assert response.status_code == 200 and response.json() == {"signed_out": True}
    assert not any(a[:3] in (["docker", "rm", "-f"], ["docker", "volume", "rm"]) for a in docker.argvs())


def test_start_without_a_volume_is_not_connected(config):
    client, _, _, writer = _rig(config)
    response = _post(client, _url("start"), b'{"folder": "site", "task": "build it"}')
    assert response.status_code == 409 and response.json()["detail"] == "not_connected"
    assert writer.calls == []


def test_sign_out_stops_jobs_and_removes_the_volume(config, audit_lines):
    client, app, docker, _ = _rig(config, volume=True)
    assert _post(client, _url("start"), b'{"folder": "site", "task": "build it"}').status_code == 200
    docker.calls.clear()
    response = _post(client, _url("sign-out"))
    assert response.status_code == 200 and response.json() == {"signed_out": True}
    argvs = docker.argvs()
    stop = next(i for i, a in enumerate(argvs) if "roost-job" in a and "stop" in a)
    assert argvs[stop][3] == "10002:10001" and argvs[stop][-1] == "4242"
    remove = argvs.index(["docker", "rm", "-f", _C])
    volume = argvs.index(["docker", "volume", "rm", "-f", _VOLUME])
    assert stop < remove < volume
    assert app.state.workspaces.status(_BOT) == "absent"
    assert _post(client, _url("status")).json() == {"installed": False, "signed_in": False}
    assert '"action": "claude_sign_out"' in audit_lines()


def test_sign_out_fails_loudly_when_the_volume_stays(config):
    client, _, docker, _ = _rig(config, volume=True)

    async def failing(argv, timeout_s):
        if list(argv)[:3] == ["docker", "volume", "rm"]:
            return _ok(code=1, stderr=b"volume is in use")
        return await docker(argv, timeout_s)

    client.app.state.workspaces._run = failing
    response = _post(client, _url("sign-out"))
    assert response.status_code == 500


def test_retire_removes_the_claude_volume(config):
    client, _, docker, _ = _rig(config, volume=True)
    path = f"/desks/{_BOT}"
    response = client.delete(path, headers=signed_headers(_SECRET, "DELETE", path, b""))
    assert response.status_code == 200
    argvs = docker.argvs()
    assert argvs.index(["docker", "rm", "-f", _C]) < argvs.index(["docker", "volume", "rm", "-f", _VOLUME])


def test_the_routes_are_signed_and_check_the_bot_id(config):
    client, *_ = _rig(config, volume=True)
    assert client.post(_url("status"), content=b"{}").status_code == 401
    assert _post(client, "/desks/not-a-bot/workspace/claude/status").status_code == 400


class _SlowInstall(_Docker):
    """The installer waits for ``release``; ``started`` is set once it runs."""

    def __init__(self) -> None:
        super().__init__()
        self.started, self.release = asyncio.Event(), asyncio.Event()

    async def __call__(self, argv, timeout_s):
        if "install.sh" in list(argv)[-1]:
            self.calls.append((list(argv), timeout_s))
            self.started.set()
            await self.release.wait()
            return _ok()
        return await super().__call__(argv, timeout_s)


async def test_a_bot_command_cannot_reap_during_the_install(config):
    docker = _SlowInstall()
    manager = WorkspaceManager(config, runner=docker, networks=EgressNetworks(runner=_no_docker))
    await manager.set_internet(_BOT, True)
    connecting = asyncio.create_task(_connect(manager, _BOT))
    await docker.started.wait()
    command = asyncio.create_task(manager.exec(_BOT, ["/bin/sh", "-c", "true"], 30))
    await asyncio.sleep(0.05)
    assert not command.done()
    assert not any("roost-job" in a and "reap" in a for a in docker.argvs())
    docker.release.set()
    state, installed = await connecting
    await command
    argvs = docker.argvs()
    install = next(i for i, a in enumerate(argvs) if "install.sh" in a[-1])
    first_reap = next(i for i, a in enumerate(argvs) if "roost-job" in a and "reap" in a)
    assert installed and state == {"installed": True, "signed_in": True} and install < first_reap


def test_a_failed_install_is_audited_as_an_error(config, audit_lines):
    client, app, docker, _ = _rig(config)
    asyncio.run(app.state.workspaces.set_internet(_BOT, True))

    async def failing_install(argv, timeout_s):
        if "install.sh" in list(argv)[-1]:
            return _ok(code=1)
        return await docker(argv, timeout_s)

    app.state.workspaces._run = failing_install
    response = _post(client, _url("connect"))
    assert response.status_code == 200
    assert '"action": "claude_connect"' in audit_lines() and '"result": "error"' in audit_lines()
    assert '"result": "ok"' not in audit_lines()
