"""roost-job reap touches only its own user's processes (docs/plans/2026-11-18-roost-technician.md, Task 1)."""

import json
import os
import subprocess
import sys
import time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "docker" / "workspace" / "roost-job"


def _load():
    loader = SourceFileLoader("roost_job", str(SCRIPT))
    module = module_from_spec(spec_from_loader("roost_job", loader))
    loader.exec_module(module)
    return module


def _setup(monkeypatch, rows):
    roost_job = _load()
    alive = {row[0]: row for row in rows}
    killed = []
    monkeypatch.setattr(roost_job.os, "getuid", lambda: 10001)
    monkeypatch.setattr(roost_job.os, "getpid", lambda: 999)
    monkeypatch.setattr(roost_job, "_procs", lambda: iter(list(alive.values())))

    def kill(pid, _sig):
        killed.append(pid)
        alive.pop(pid, None)

    monkeypatch.setattr(roost_job.os, "kill", kill)
    monkeypatch.setattr(roost_job, "SETTLE_S", 0.0)
    return roost_job, killed


def test_reap_skips_and_does_not_count_another_users_processes(monkeypatch):
    # _procs yields (pid, state, ppid, sid, uid); our uid is 10001
    rows = [(50, "S", 1, 50, 10002), (60, "S", 1, 60, 10001)]
    roost_job, killed = _setup(monkeypatch, rows)
    assert roost_job.reap(keep=set()) == 0
    assert killed == [60]


def test_reap_keeps_its_own_users_kept_sessions(monkeypatch):
    rows = [(60, "S", 1, 60, 10001), (70, "S", 1, 70, 10001)]
    roost_job, killed = _setup(monkeypatch, rows)
    assert roost_job.reap(keep={70}) == 0
    assert killed == [60]


# --- final review fixes: the coder's login session (I1), the jobs folder and symlinks (C1b), the log tail (I2) ---

def _coder(monkeypatch, tmp_path, rows, sid_text):
    roost_job, killed = _setup(monkeypatch, rows)
    monkeypatch.setattr(roost_job.os, "getuid", lambda: 10002)
    monkeypatch.setenv("HOME", str(tmp_path))
    if sid_text is not None:
        (tmp_path / ".roost-login-sid").write_text(sid_text)
    return roost_job, killed


def test_reap_as_coder_spares_the_owners_sign_in(monkeypatch, tmp_path):
    rows = [(80, "S", 1, 80, 10002), (90, "S", 1, 90, 10002)]
    roost_job, killed = _coder(monkeypatch, tmp_path, rows, "80\n")
    assert roost_job.reap(keep=set()) == 0
    assert killed == [90]


@pytest.mark.parametrize("sid_text", [None, "not a number", ""])
def test_reap_as_coder_ignores_a_missing_or_bad_sign_in_file(monkeypatch, tmp_path, sid_text):
    rows = [(80, "S", 1, 80, 10002)]
    roost_job, killed = _coder(monkeypatch, tmp_path, rows, sid_text)
    assert roost_job.reap(keep=set()) == 0
    assert killed == [80]


def test_reap_as_the_bot_never_reads_a_sign_in_file(monkeypatch, tmp_path):
    rows = [(80, "S", 1, 80, 10001)]
    roost_job, killed = _setup(monkeypatch, rows)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".roost-login-sid").write_text("80")
    assert roost_job.reap(keep=set()) == 0
    assert killed == [80]


def _run(jobs: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "ROOST_JOBS_DIR": str(jobs)}
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], env=env, capture_output=True, text=True,
                          timeout=10, check=False)


def _wait_for(path: Path) -> None:
    deadline = time.monotonic() + 5
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)


def test_start_uses_the_jobs_dir_from_the_env_and_never_follows_a_planted_link(tmp_path):
    jobs, secret = tmp_path / "jobs", tmp_path / "login.json"
    jobs.mkdir()
    secret.write_text("keep me")
    (jobs / "j1.log").symlink_to(secret)
    (jobs / "j1.exit").symlink_to(secret)
    started = _run(jobs, "start", "j1", "echo hello")
    assert started.returncode == 0 and started.stdout.strip().isdigit()
    _wait_for(jobs / "j1.exit")
    assert secret.read_text() == "keep me"
    assert not (jobs / "j1.log").is_symlink() and (jobs / "j1.log").read_text() == "hello\n"
    assert (jobs / "j1.exit").read_text() == "0"


def _status(monkeypatch, capsys, jobs: Path, *args: str) -> dict:
    roost_job = _load()
    monkeypatch.setenv("ROOST_JOBS_DIR", str(jobs))
    monkeypatch.setattr(roost_job, "_procs", lambda: iter([]))
    assert roost_job.main(["roost-job", "status", *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_status_refuses_a_symlinked_log_and_honours_the_tail(monkeypatch, capsys, tmp_path):
    jobs, secret = tmp_path / "jobs", tmp_path / "login.json"
    jobs.mkdir()
    secret.write_text("the login")
    (jobs / "j1.log").symlink_to(secret)
    (jobs / "j1.exit").symlink_to(secret)
    assert _status(monkeypatch, capsys, jobs, "j1", "77") == {"running": False, "exit_code": None, "log": ""}
    (jobs / "j2.log").write_text("a" * 5000 + "the end")
    assert len(_status(monkeypatch, capsys, jobs, "j2", "77")["log"]) == 4000      # a bot job's tail
    assert _status(monkeypatch, capsys, jobs, "j2", "77", "7")["log"] == "the end"
    assert len(_status(monkeypatch, capsys, jobs, "j2", "77", "64000")["log"]) == 5007


def test_status_with_a_bad_tail_is_a_usage_error(tmp_path):
    assert _load().main(["roost-job", "status", "j1", "77", "x"]) == 2
    assert _load().main(["roost-job", "status", "j1", "77", "0"]) == 2


# --- the SSH brake's shared connection (owner, 2026-12-17): a young ssh mux master and its helpers outlive a run ---

def test_reap_spares_a_shared_ssh_connection_and_its_helpers(monkeypatch):
    # (pid, state, ppid, sid, uid): the master 80 runs the jump 81, which runs the proxy 82; 90 is an ordinary stray
    rows = [(80, "S", 1, 60, 10001), (81, "S", 80, 60, 10001), (82, "S", 81, 60, 10001), (90, "S", 1, 60, 10001)]
    roost_job, killed = _setup(monkeypatch, rows)
    monkeypatch.setattr(roost_job, "_ssh_shares", lambda: {80})
    assert roost_job.reap(keep=set()) == 0
    assert killed == [90]


@pytest.mark.parametrize(("cmdline", "exe", "age_s", "kept"), [
    (b"ssh: /tmp/ssh-0a1b2c [mux]\x00", "/usr/bin/ssh", 60.0, True),
    (b"ssh: /tmp/ssh-0a1b2c [mux]\x00", "/usr/bin/ssh", 16 * 60.0, False),     # past ControlPersist's 10 min, and more
    (b"ssh: /tmp/ssh-0a1b2c [mux]\x00", "/usr/bin/python3", 60.0, False),      # a renamed process is not ssh
    (b"ssh -N -L 8080:x:80 host\x00", "/usr/bin/ssh", 60.0, False),            # a plain ssh is reaped as before
    (b"ssh: /workspace/sock [mux]\x00", "/usr/bin/ssh", 60.0, False),          # only the image's own ControlPath
])
def test_only_a_young_real_ssh_master_on_the_images_path_counts(cmdline, exe, age_s, kept):
    assert _load().is_ssh_share(cmdline, exe, age_s) is kept
