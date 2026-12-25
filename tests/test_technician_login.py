"""Signing Claude Code in from the Mac's Terminal (docs/plans/2026-11-18-roost-technician.md, Task 5)."""

from __future__ import annotations

import subprocess

import pytest

from roost.keeper.technician import auth_status_argv, inspect_volume_argv, login_argv, version_argv
from roost.keeper.workspace_prefix import container_name
from roost.technician import login

BOT = "3f2b8c1e-5a4d-4c3b-9e8f-1a2b3c4d5e6f"


RUNNING = ("docker", "inspect", "-f", "{{.State.Running}}", container_name(BOT))


class Docker:
    """A fake ``subprocess.run``: answers by argv, records every call."""

    def __init__(self, answers: dict[tuple[str, ...], tuple[int, str]]) -> None:
        self.answers, self.calls = answers, []

    def __call__(self, argv, **_kw):
        self.calls.append(list(argv))
        code, out = self.answers.get(tuple(argv), (1, ""))
        return subprocess.CompletedProcess(argv, code, stdout=out, stderr="")


def _present() -> dict[tuple[str, ...], tuple[int, str]]:
    return {RUNNING: (0, "true\n"), tuple(inspect_volume_argv(BOT)): (0, ""), tuple(version_argv(BOT)): (0, "2.1.321")}


@pytest.fixture
def execs(monkeypatch):
    seen: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(login.os, "execvp", lambda f, a: seen.append((f, list(a))))
    return seen


def test_login_execs_the_exact_argv(monkeypatch, execs):
    monkeypatch.setattr(login, "_run", Docker(_present()))
    login.main([BOT])
    assert execs == [("docker", login_argv(BOT))]


def test_login_refuses_a_bad_bot_id(monkeypatch, execs, capsys):
    run = Docker(_present())
    monkeypatch.setattr(login, "_run", run)
    assert login.main(["../etc; rm -rf /"]) == 2
    assert login.main([]) == 2
    assert execs == [] and run.calls == []
    assert "bot's id" in capsys.readouterr().err


def test_login_without_a_volume_says_connect_first(monkeypatch, execs, capsys):
    answers = {RUNNING: (0, "true\n")}
    monkeypatch.setattr(login, "_run", Docker(answers))
    assert login.main([BOT]) == 2
    assert execs == []
    assert "Ask the bot to connect Claude Code first." in capsys.readouterr().out


def test_status_prints_only_the_two_facts(monkeypatch, capsys):
    secret = '{"loggedIn": true, "email": "me@example.com", "token": "sk-ant-oat01-xyz"}'
    answers = {**_present(), tuple(auth_status_argv(BOT)): (0, secret)}
    monkeypatch.setattr(login, "_run", Docker(answers))
    assert login.main(["--status", BOT]) == 0
    out = capsys.readouterr().out
    assert out == "installed: yes\nsigned in: yes\n"


def test_status_not_installed_or_signed_out(monkeypatch, capsys):
    monkeypatch.setattr(login, "_run", Docker({}))
    assert login.main(["--status", BOT]) == 0
    assert capsys.readouterr().out == "installed: no\nsigned in: no\n"
    answers = {**_present(), tuple(auth_status_argv(BOT)): (0, '{"loggedIn": false}')}
    monkeypatch.setattr(login, "_run", Docker(answers))
    login.main(["--status", BOT])
    assert capsys.readouterr().out == "installed: yes\nsigned in: no\n"


def test_status_garbled_output_counts_as_signed_out(monkeypatch, capsys):
    answers = {**_present(), tuple(auth_status_argv(BOT)): (0, "not json")}
    monkeypatch.setattr(login, "_run", Docker(answers))
    login.main(["--status", BOT])
    assert capsys.readouterr().out == "installed: yes\nsigned in: no\n"


def test_login_with_a_stopped_box_says_so_plainly(monkeypatch, execs, capsys):
    answers = {**_present(), RUNNING: (0, "false\n")}
    monkeypatch.setattr(login, "_run", Docker(answers))
    assert login.main([BOT]) == 2
    assert execs == []
    assert "workspace isn't running" in capsys.readouterr().out


def test_status_says_not_installed_when_the_version_check_fails(monkeypatch, capsys):
    answers = {**_present(), tuple(version_argv(BOT)): (127, ""), tuple(auth_status_argv(BOT)): (0, '{"loggedIn": true}')}
    monkeypatch.setattr(login, "_run", Docker(answers))
    login.main(["--status", BOT])
    assert capsys.readouterr().out == "installed: no\nsigned in: no\n"
