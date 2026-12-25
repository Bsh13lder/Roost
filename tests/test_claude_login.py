"""Log in to Claude from the phone (owner, 2026-11-12: "add a login button in Settings, I'll log in with my phone,
I don't have the computer here").

``ClaudeLogin`` runs ``claude auth login`` with pipes: ``start`` returns the sign-in link the CLI prints (only a
Claude address), ``finish`` hands it the code the owner pasted and reads the login status afterwards. One sign-in at
a time, gone after ``CLAUDE_LOGIN_PENDING_S``; the code is never logged or echoed."""

from __future__ import annotations

import logging

import pytest

from roost.constants import CLAUDE_LOGIN_PENDING_S
from roost.llm.claude_login import ClaudeLogin, ClaudeLoginError, clean_code

_URL = ("https://claude.com/cai/oauth/authorize?code=true&client_id=abc&response_type=code"
        "&redirect_uri=https%3A%2F%2Fplatform.claude.com%2Foauth%2Fcode%2Fcallback&state=s")
_CODE = "AbC123_xyz-987#state-part"


class _Proc:
    def __init__(self, lines: list[bytes], *, logs_in: bool = True, status: list[str] | None = None) -> None:
        self.lines = list(lines)
        self.written = b""
        self.killed = False
        self.logs_in = logs_in
        self.status = status

    async def readline(self) -> bytes:
        return self.lines.pop(0) if self.lines else b""

    async def write(self, data: bytes) -> None:
        self.written += data
        if self.status is not None and self.logs_in:
            self.status[0] = "logged in until 2027-11-12 10:00 UTC"

    async def wait(self, timeout_s: float) -> int:
        return 0

    def kill(self) -> None:
        self.killed = True


def _rig(*procs: _Proc, logs_in: bool = True):
    status = ["expired"]
    queue = list(procs)
    for proc in queue:
        proc.status, proc.logs_in = status, logs_in and proc.logs_in
    now = [100.0]

    async def spawn() -> _Proc:
        return queue.pop(0)

    login = ClaudeLogin(spawn=spawn, status=lambda: status[0], clock=lambda: now[0])
    return login, status, now


def _printing_url() -> _Proc:
    return _Proc([b"Opening browser to sign in\xe2\x80\xa6\n", f"If the browser didn't open, visit: {_URL}\n".encode()])


async def test_start_returns_the_cli_sign_in_link():
    login, _, _ = _rig(_printing_url())
    assert await login.start() == _URL
    assert login.pending


async def test_finish_hands_the_code_to_the_cli_and_reads_the_status():
    proc = _printing_url()
    login, _, _ = _rig(proc)
    await login.start()

    status = await login.finish(_CODE)

    assert proc.written == (_CODE + "\n").encode()
    assert status == "logged in until 2027-11-12 10:00 UTC"
    assert not login.pending


async def test_a_code_that_does_not_log_in_says_so():
    login, _, _ = _rig(_printing_url(), logs_in=False)
    await login.start()
    with pytest.raises(ClaudeLoginError, match="didn't work"):
        await login.finish(_CODE)
    assert not login.pending


async def test_a_code_without_a_started_sign_in_is_refused():
    login, _, _ = _rig()
    with pytest.raises(ClaudeLoginError, match="Start"):
        await login.finish(_CODE)


async def test_a_link_that_is_not_claude_is_never_handed_out():
    proc = _Proc([b"visit: https://evil.example/oauth?x=1\n"])
    login, _, _ = _rig(proc)
    with pytest.raises(ClaudeLoginError):
        await login.start()
    assert proc.killed and not login.pending


async def test_no_link_at_all_ends_the_cli():
    proc = _Proc([b"something went wrong\n"])
    login, _, _ = _rig(proc)
    with pytest.raises(ClaudeLoginError):
        await login.start()
    assert proc.killed


async def test_a_second_start_ends_the_first_sign_in():
    first, second = _printing_url(), _printing_url()
    login, _, _ = _rig(first, second)
    await login.start()
    await login.start()
    assert first.killed and not second.killed


async def test_an_old_sign_in_expires():
    proc = _printing_url()
    login, _, now = _rig(proc)
    await login.start()
    now[0] += CLAUDE_LOGIN_PENDING_S + 1
    with pytest.raises(ClaudeLoginError, match="Start"):
        await login.finish(_CODE)
    assert proc.killed


async def test_the_code_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    login, _, _ = _rig(_printing_url(), logs_in=False)
    await login.start()
    with pytest.raises(ClaudeLoginError) as err:
        await login.finish(_CODE)
    assert _CODE not in caplog.text and _CODE not in str(err.value)


async def test_a_cli_that_cannot_start_says_so():
    async def spawn():
        raise FileNotFoundError("claude")

    login = ClaudeLogin(spawn=spawn, status=lambda: "expired")
    with pytest.raises(ClaudeLoginError, match="couldn't start"):
        await login.start()


@pytest.mark.parametrize("raw", ["", "   ", "a b", "x" * 600, "code\nmore", "c;rm -rf", "<script>"])
def test_clean_code_refuses_what_is_not_a_code(raw):
    assert clean_code(raw) is None


def test_clean_code_trims_spaces():
    assert clean_code(f"  {_CODE}\n") == _CODE
