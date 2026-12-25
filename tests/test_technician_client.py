"""The gateway's side of the Technician's keeper routes (docs/plans/2026-11-18-roost-technician.md, Task 4): each
``KeeperDesk`` Claude Code call is one signed POST that waits past the keeper's install bound (Ruling 8), and the
keeper's 409 details become their own errors."""

from __future__ import annotations

import json

import httpx
import pytest

from roost.config import RoostConfig
from roost.desk import ClaudeInternetOff, ClaudeNotConnected, DeskUnavailable, TooManyJobs
from roost.desk.client import KeeperDesk
from roost.technician.constants import KEEPER_CLAUDE_REQUEST_TIMEOUT_S

_BOT_ID = "77777777-7777-4777-8777-777777777777"
_BASE = f"/desks/{_BOT_ID}/workspace/claude"


@pytest.fixture
def config(tmp_path) -> RoostConfig:
    return RoostConfig(server_secret="x" * 32, database_dir=tmp_path / "data", desks_dir=tmp_path / "desks",
                       keeper_secret="k" * 32)


def _desk(config, reply: httpx.Response, seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content), request.extensions["timeout"]["read"],
                     "X-Roost-Sig" in request.headers))
        return reply

    return KeeperDesk(config, _BOT_ID, transport=httpx.MockTransport(handler))


async def test_each_call_posts_its_verb_signed_with_the_long_wait(config):
    seen: list = []
    state = {"installed": True, "signed_in": False}
    desk = _desk(config, httpx.Response(200, json=state), seen)
    assert await desk.claude_connect() == state
    assert await desk.claude_status() == state
    await desk.claude_sign_out()
    assert [path for path, *_ in seen] == [f"{_BASE}/connect", f"{_BASE}/status", f"{_BASE}/sign-out"]
    assert all(body == {} and wait == KEEPER_CLAUDE_REQUEST_TIMEOUT_S and signed for _, body, wait, signed in seen)


async def test_start_sends_the_folder_and_task_and_returns_the_job(config):
    seen: list = []
    job = {"id": "j3", "command": "claude …", "running": True, "exit_code": None, "log": "", "user": "coder"}
    desk = _desk(config, httpx.Response(200, json={"job": job}), seen)
    assert await desk.claude_start("site", "Fix it") == job
    assert seen[0][:2] == (f"{_BASE}/start", {"folder": "site", "task": "Fix it"})


@pytest.mark.parametrize("detail,error", [
    ("internet_off", ClaudeInternetOff), ("not_connected", ClaudeNotConnected), ("too_many_jobs", TooManyJobs),
    ("something_else", DeskUnavailable),
])
async def test_a_409_detail_is_its_own_error(config, detail, error):
    desk = _desk(config, httpx.Response(409, json={"detail": detail}), [])
    with pytest.raises(error):
        await desk.claude_start("site", "Fix it")


async def test_a_409_without_json_and_a_500_are_unavailable(config):
    for reply in (httpx.Response(409, text="no"), httpx.Response(500, json={"detail": "boom"})):
        with pytest.raises(DeskUnavailable):
            await _desk(config, reply, []).claude_connect()
