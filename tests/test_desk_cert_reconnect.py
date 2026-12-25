"""Vault: certificates, security review (2026-12-03): the keeper now stops and starts a bot's computer to install a
certificate (and stops it to remove one) under the gateway's desk, which still holds its old DevTools connection.
The next page call must reconnect cleanly: the dead connection is dropped, the keeper's start hands out the new
token, and the call (``use_certificate``'s reopen of the page) runs on a fresh connection, so a fresh Brave starts
and reads the certificate. No Docker, no real browser."""

from __future__ import annotations

import httpx
import pytest

from roost.config import RoostConfig
from roost.desk.cdp import CdpClientError
from roost.desk.client import KeeperDesk
from roost.desk.control import ControlMark

_BOT_ID = "00000000-0000-4000-8000-000000000001"
_URL = "https://sede.dgt.gob.es/acceso"


@pytest.fixture
def config(tmp_path) -> RoostConfig:
    return RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "data", desks_dir=tmp_path / "desks",
                       keeper_secret="k" * 32)


class _Page:
    """A page on one DevTools connection; once ``dead`` (its computer stopped under it) every call fails."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.dead = False
        self.closed = False
        self.opened: list[str] = []

    async def open_page(self, url: str, reuse_tab: bool = False) -> str:
        if self.dead:
            raise CdpClientError("connection closed")
        self.opened.append(url)
        return f"opened {url}"

    async def follow_front_tab(self) -> bool:
        return False

    async def close(self) -> None:
        self.closed = True


class _Keeper:
    """The keeper's start (a new token each time it really starts) and status; ``restart`` is the certificate
    route stopping and starting the computer, ``stop`` its removal."""

    def __init__(self) -> None:
        self.state = "absent"
        self.tokens = 0
        self.starts = 0

    def restart(self) -> None:
        self.state = "running"
        self.tokens += 1

    def stop(self) -> None:
        self.state = "stopped"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"browser": "stopped", "workspace": "absent", "computer": self.state})
        self.starts += 1
        if self.state != "running":
            self.restart()
        return httpx.Response(200, json={"computer": "running", "cdp_token": f"t{self.tokens}",
                                         "vnc_token": "v", "fresh": False})


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _desk(config, keeper: _Keeper, clock: _Clock) -> tuple[KeeperDesk, list[_Page]]:
    pages: list[_Page] = []

    async def connect(relay_url: str, token: str) -> _Page:
        pages.append(_Page(token))
        return pages[-1]

    desk = KeeperDesk(config, _BOT_ID, transport=httpx.MockTransport(keeper), computer="linux",  # type: ignore[arg-type]
                      connect_page=connect, control_mark=lambda: ControlMark(epoch=1, held=False),  # type: ignore[arg-type]
                      clock=clock)
    return desk, pages


async def test_right_after_an_install_restart_the_reopen_runs_on_a_fresh_connection(config):
    keeper, clock = _Keeper(), _Clock()
    desk, pages = _desk(config, keeper, clock)
    await desk.open_page(_URL)
    (old,) = pages
    assert old.token == "t1"
    keeper.restart()                       # the certificate route: stop, start (new tokens), import
    old.dead = True
    assert await desk.open_page(_URL) == f"opened {_URL}"      # cert_use's reopen of the page
    assert old.closed and [page.token for page in pages] == ["t1", "t2"]
    assert pages[-1].opened == [_URL]
    assert await desk.open_page(_URL) == f"opened {_URL}"      # and the calls after it stay on that connection
    assert len(pages) == 2


async def test_after_a_removal_stopped_the_computer_the_next_call_starts_it_again(config):
    keeper, clock = _Keeper(), _Clock()
    desk, pages = _desk(config, keeper, clock)
    await desk.open_page(_URL)
    keeper.stop()                          # the removal: the computer is stopped under the desk
    pages[0].dead = True
    clock.now += 3600                      # long after: the desk asks the keeper and finds it asleep
    assert await desk.open_page(_URL) == f"opened {_URL}"
    assert pages[0].closed and [page.token for page in pages] == ["t1", "t2"]
    assert keeper.state == "running"
