"""Log in to Claude from the phone (owner, 2026-11-12): the bundled CLI's ``claude auth login``, run with pipes.

``start`` spawns the CLI and returns the sign-in link it prints (only an https link on ``CLAUDE_LOGIN_URL_HOSTS``);
the owner signs in on the phone and pastes the code Claude shows; ``finish`` writes that code to the CLI, waits for it
to exit and reads the login status the same way ``make claude-status`` does. At most one sign-in waits at a time, and
it is ended after ``CLAUDE_LOGIN_PENDING_S``. The code is never logged, stored or put in an error."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, Protocol
from urllib.parse import urlsplit

from roost.constants import (
    CLAUDE_LOGIN_ARGV, CLAUDE_LOGIN_CODE_MAX, CLAUDE_LOGIN_CODE_RE, CLAUDE_LOGIN_FINISH_TIMEOUT_S,
    CLAUDE_LOGIN_LINK_LINES_MAX, CLAUDE_LOGIN_LINK_TIMEOUT_S, CLAUDE_LOGIN_PENDING_S, CLAUDE_LOGIN_STRIPPED_ENV,
    CLAUDE_LOGIN_URL_HOSTS,
)
from roost.llm.claude_status import credentials_path, describe_login

logger = logging.getLogger(__name__)

CANT_START_TEXT = "Roost couldn't start the Claude sign-in. Try again in a minute."
NO_LINK_TEXT = "The Claude sign-in didn't give a link. Try again."
START_FIRST_TEXT = "Start the sign-in first, then paste the code Claude shows you."
BAD_CODE_TEXT = "That code didn't work. Start again and paste the whole code."

_URL_RE = re.compile(r"https://\S+")
_CODE_RE = re.compile(CLAUDE_LOGIN_CODE_RE)
_LOGGED_IN_PREFIX = "logged in"


class ClaudeLoginError(Exception):
    """A plain-words reason the sign-in didn't work; safe to show as it is."""


class LoginProcess(Protocol):
    async def readline(self) -> bytes: ...
    async def write(self, data: bytes) -> None: ...
    async def wait(self, timeout_s: float) -> int: ...
    def kill(self) -> None: ...


@dataclass(frozen=True)
class _Pending:
    process: LoginProcess
    started_at: float


def clean_code(raw: str) -> str | None:
    """The pasted code without surrounding spaces, or None when it can't be one."""
    code = raw.strip()
    if not code or len(code) > CLAUDE_LOGIN_CODE_MAX or not _CODE_RE.fullmatch(code):
        return None
    return code


def claude_link(line: str) -> str | None:
    """The https link on a Claude host in one line of the CLI's output, else None."""
    for found in _URL_RE.findall(line):
        if (urlsplit(found).hostname or "") in CLAUDE_LOGIN_URL_HOSTS:
            return found
    return None


def login_status() -> str:
    """``logged in until …``, ``expired`` or ``not logged in`` (``roost.llm.claude_status``)."""
    return describe_login(credentials_path(), int(time.time() * 1000))


def is_logged_in(status: str) -> bool:
    return status.startswith(_LOGGED_IN_PREFIX)


class _CliProcess:
    """``asyncio`` subprocess behind ``LoginProcess``."""

    def __init__(self, proc: asyncio.subprocess.Process) -> None:
        self._proc = proc

    async def readline(self) -> bytes:
        assert self._proc.stdout is not None
        return await self._proc.stdout.readline()

    async def write(self, data: bytes) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.write(data)
        await self._proc.stdin.drain()

    async def wait(self, timeout_s: float) -> int:
        return await asyncio.wait_for(self._proc.wait(), timeout_s)

    def kill(self) -> None:
        if self._proc.returncode is None:
            self._proc.kill()


async def spawn_cli() -> LoginProcess:
    env = {k: v for k, v in os.environ.items() if k not in CLAUDE_LOGIN_STRIPPED_ENV}
    proc = await asyncio.create_subprocess_exec(
        *CLAUDE_LOGIN_ARGV, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT, env=env)
    return _CliProcess(proc)


class ClaudeLogin:
    """One install's Claude sign-in, waiting for its code (``app.state.claude_login``)."""

    def __init__(self, *, spawn: Callable[[], Awaitable[LoginProcess]] = spawn_cli,
                 status: Callable[[], str] = login_status, clock: Callable[[], float] = time.monotonic) -> None:
        self._spawn = spawn
        self._status = status
        self._clock = clock
        self._pending: _Pending | None = None
        self._lock = asyncio.Lock()

    @property
    def pending(self) -> bool:
        return self._live() is not None

    def status(self) -> str:
        return self._status()

    async def start(self) -> str:
        """End any waiting sign-in, start a new one and return its link."""
        async with self._lock:
            self._end()
            try:
                process = await self._spawn()
            except OSError as exc:
                logger.warning("could not start the Claude sign-in: %s", type(exc).__name__)
                raise ClaudeLoginError(CANT_START_TEXT) from None
            link = await self._read_link(process)
            if link is None:
                process.kill()
                logger.warning("the Claude sign-in printed no Claude link")
                raise ClaudeLoginError(NO_LINK_TEXT)
            self._pending = _Pending(process, self._clock())
            logger.info("Claude sign-in started from Settings")
            return link

    async def finish(self, code: str) -> str:
        """Hand the code to the waiting sign-in; the new status when it logged in, else ``ClaudeLoginError``."""
        async with self._lock:
            pending = self._live()
            if pending is None:
                self._end()
                raise ClaudeLoginError(START_FIRST_TEXT)
            self._pending = None
            try:
                await pending.process.write(code.encode() + b"\n")
                await pending.process.wait(CLAUDE_LOGIN_FINISH_TIMEOUT_S)
            except (OSError, asyncio.TimeoutError) as exc:
                logger.warning("the Claude sign-in did not finish: %s", type(exc).__name__)
            finally:
                pending.process.kill()
            status = self._status()
            if not is_logged_in(status):
                logger.warning("a Claude sign-in code did not log in (%s)", status)
                raise ClaudeLoginError(BAD_CODE_TEXT)
            logger.info("Claude sign-in done from Settings: %s", status)
            return status

    async def _read_link(self, process: LoginProcess) -> str | None:
        async def scan() -> str | None:
            for _ in range(CLAUDE_LOGIN_LINK_LINES_MAX):
                line = await process.readline()
                if not line:
                    return None
                link = claude_link(line.decode("utf-8", errors="replace"))
                if link is not None:
                    return link
            return None

        try:
            return await asyncio.wait_for(scan(), CLAUDE_LOGIN_LINK_TIMEOUT_S)
        except asyncio.TimeoutError:
            return None

    def _live(self) -> _Pending | None:
        pending = self._pending
        if pending is None or self._clock() - pending.started_at > CLAUDE_LOGIN_PENDING_S:
            return None
        return pending

    def _end(self) -> None:
        if self._pending is not None:
            self._pending.process.kill()
            self._pending = None
