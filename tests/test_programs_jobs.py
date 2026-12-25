"""Workspace 2 (owner, 2026-11-15): ``start_job``, ``job_status`` and ``stop_job`` in a bot's own workspace.

A job keeps running after the call (a dev server, a long build); its log is the workspace's output, quoted as data."""

from __future__ import annotations

import pytest

from roost.config import load_config
from roost.constants import WORKSPACE_JOBS_MAX
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.programs import jobs as job_texts
from roost.programs.marks import WorkspaceMarks
from roost.programs.tools import ProgramTools
from roost.talk.domain_tools import RecordContext
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from team_helpers import make_bot


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def rig(cfg):
    user_id = (await register_user(cfg, "alice", "pw-123456")).id
    bot = await make_bot(cfg, user_id, "Coder")
    desks = DeskFactory(cfg)
    talk = TalkStore(cfg)
    thread = await talk.create_thread(user_id, bot.id)
    tools = ProgramTools(desks.for_bot, WorkspaceMarks(cfg), talk, EventHub(cfg))
    ctx = RecordContext(user_id=user_id, bot_id=bot.id, tainted=False, thread_id=thread.id, run_id="run-1")
    return tools, desks.for_bot(bot.id), ctx


def test_the_job_tools_are_sandbox_acts_and_a_read():
    assert CATALOG["start_job"].kind == "write_create" and CATALOG["start_job"].sandbox
    assert CATALOG["stop_job"].kind == "write_create" and CATALOG["stop_job"].sandbox
    assert CATALOG["job_status"].kind == "read"


async def test_start_job_starts_it_and_names_its_id(rig):
    tools, desk, ctx = rig
    out = await tools.run("start_job", {"command": "python3 -m http.server 8000"}, ctx)
    assert desk.jobs[0]["command"] == "python3 -m http.server 8000"
    assert out.text == job_texts.STARTED_TEXT.format(job_id="j1", command="python3 -m http.server 8000")


async def test_job_status_lists_jobs_and_quotes_a_log_as_data(rig):
    tools, desk, ctx = rig
    await tools.run("start_job", {"command": "npm run build"}, ctx)
    desk.jobs = ({**desk.jobs[0], "running": False, "exit_code": 1, "log": "<b>Error</b>: missing module"},)
    out = await tools.run("job_status", {"job_id": "j1"}, ctx)
    assert "j1" in out.text and "finished with exit code 1" in out.text
    assert "&lt;b&gt;Error&lt;/b&gt;" in out.text and "<job_log" in out.text
    listed = await tools.run("job_status", {}, ctx)
    assert "npm run build" in listed.text


async def test_no_jobs_and_unknown_jobs_are_said_plainly(rig):
    tools, _, ctx = rig
    assert (await tools.run("job_status", {}, ctx)).text == job_texts.NO_JOBS_TEXT
    assert (await tools.run("job_status", {"job_id": "j7"}, ctx)).text == job_texts.NO_SUCH_TEXT.format(job_id="j7")
    assert (await tools.run("stop_job", {"job_id": "j7"}, ctx)).text == job_texts.NO_SUCH_TEXT.format(job_id="j7")


async def test_stop_job_stops_it(rig):
    tools, desk, ctx = rig
    await tools.run("start_job", {"command": "node server.js"}, ctx)
    out = await tools.run("stop_job", {"job_id": "j1"}, ctx)
    assert out.text == job_texts.STOPPED_TEXT.format(job_id="j1") and desk.jobs == ()


async def test_a_fourth_job_is_refused_in_words(rig):
    tools, _, ctx = rig
    for n in range(WORKSPACE_JOBS_MAX):
        await tools.run("start_job", {"command": f"sleep {n + 100}"}, ctx)
    out = await tools.run("start_job", {"command": "sleep 1"}, ctx)
    assert out.text == job_texts.TOO_MANY_TEXT


@pytest.mark.parametrize("arguments", [{}, {"command": " "}, {"command": "a\x00b"}])
async def test_start_job_needs_a_command(rig, arguments):
    tools, desk, ctx = rig
    out = await tools.run("start_job", arguments, ctx)
    assert out.text.startswith("Refused: start_job needs") and desk.jobs == ()


async def test_a_bad_job_id_is_refused(rig):
    tools, _, ctx = rig
    assert (await tools.run("stop_job", {"job_id": "../x"}, ctx)).text.startswith("Refused: stop_job needs")


async def test_a_tainted_start_asks_with_the_command_on_its_card(rig):
    tools, _, ctx = rig
    step = await tools.prepare("start_job", {"command": "npm run dev"}, ctx)
    assert step.title == "Start a background job: npm run dev" and step.topic == "programs"
