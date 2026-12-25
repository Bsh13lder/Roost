"""The SSH brake in a bot's workspace (owner, 2026-12-17, after a bot guessing user names got the owner's home
banned by a server's fail2ban): roost-ssh-proxy opens at most 3 new connections to one server in 10 minutes.
The script is run here for real with a fake `nc` first on PATH."""

import os
import stat
import subprocess
from pathlib import Path

import pytest

IMAGE = Path(__file__).resolve().parent.parent / "docker" / "workspace"
PROXY = IMAGE / "roost-ssh-proxy"
SSH_CONFIG = IMAGE / "roost-ssh.conf"


@pytest.fixture
def run_proxy(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_nc = bin_dir / "nc"
    fake_nc.write_text("#!/bin/sh\necho \"nc $*\"\n")
    fake_nc.chmod(fake_nc.stat().st_mode | stat.S_IEXEC)
    tries = tmp_path / "tries"

    def run(host: str, port: str = "22") -> subprocess.CompletedProcess[str]:
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HTTPS_PROXY": "http://10.0.0.1:18803/",
               "ROOST_SSH_TRIES_DIR": str(tries)}
        return subprocess.run(["/bin/sh", str(PROXY), host, port], env=env, capture_output=True, text=True,
                              check=False)

    run.tries = tries  # type: ignore[attr-defined]
    return run


def test_three_connections_to_one_server_go_through(run_proxy):
    for _ in range(3):
        done = run_proxy("203.0.113.9")
        assert done.returncode == 0
        assert done.stdout.strip() == "nc -X connect -x 10.0.0.1:18803 203.0.113.9 22"


def test_the_fourth_in_ten_minutes_is_refused_with_why_and_what_to_do(run_proxy):
    for _ in range(3):
        run_proxy("203.0.113.9")
    done = run_proxy("203.0.113.9")
    assert done.returncode == 1
    assert done.stdout == ""
    assert "3 SSH connections to 203.0.113.9" in done.stderr
    assert "don't try other user names" in done.stderr
    assert "ask the user" in done.stderr


def test_the_brake_counts_each_server_apart(run_proxy):
    for _ in range(3):
        run_proxy("203.0.113.9")
    assert run_proxy("198.51.100.7").returncode == 0


def test_tries_older_than_ten_minutes_no_longer_count(run_proxy):
    run_proxy.tries.mkdir()
    old = "1000000000\n1000000001\n1000000002\n"
    (run_proxy.tries / "203.0.113.9").write_text(old)
    assert run_proxy("203.0.113.9").returncode == 0


def test_git_hosts_have_no_brake(run_proxy):
    for _ in range(6):
        assert run_proxy("github.com").returncode == 0


def test_a_host_name_cannot_write_outside_the_tries_folder(run_proxy, tmp_path: Path):
    assert run_proxy("../../evil").returncode == 0
    assert not (tmp_path / "evil").exists()
    assert sorted(os.listdir(run_proxy.tries)) == [".._.._evil"]


def test_no_proxy_still_says_the_workspace_has_no_internet(tmp_path: Path):
    done = subprocess.run(["/bin/sh", str(PROXY), "203.0.113.9", "22"],
                          env={"PATH": "/usr/bin:/bin", "ROOST_SSH_TRIES_DIR": str(tmp_path)},
                          capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert "no internet" in done.stderr


def test_repeated_commands_share_one_connection_and_the_bots_own_server_list_comes_first():
    text = SSH_CONFIG.read_text()
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    # ssh takes the first value it meets, so the bot's own list (a route the user gave it) wins.
    assert lines[0] == "Include /workspace/.home/.ssh/config"
    assert "ControlMaster auto" in lines
    assert "ControlPath /tmp/ssh-%C" in lines
    assert "ControlPersist 10m" in lines
