"""The Technician's tools (docs/plans/2026-11-18-roost-technician.md, Task 4): connect_claude_code and
sign_out_claude_code always ask (an Allow card, in every mode, Auto-edit included); claude_code runs in a clean run
and asks in a tainted one, your own chat included (unlike start_job); claude_code_status says two facts and nothing
else. A FakeDesk stands in for the keeper: nothing here starts Docker or Claude Code."""

from __future__ import annotations

import pytest

from roost.approvals import floor, topics
from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import ApprovalCard, ApprovalState
from roost.approvals.rows import with_rows
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory, DeskUnavailable
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.programs import jobs as job_texts
from roost.programs.internet import WorkspaceInternet
from roost.programs.marks import WorkspaceMarks
from roost.programs.tools import ProgramLimits
from roost.programs.wrap import UNAVAILABLE_TEXT
from roost.talk.domain_tools import DomainTools, RecordContext
from roost.talk.gate import Gate, GateContext, judge
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import group_of
from roost.talk.tools import EVERY_BOT_TOOLS, helper_tool_names
from roost.technician import texts
from roost.technician.constants import KEEPER_CLAUDE_REQUEST_TIMEOUT_S, TECHNICIAN_TOOLS
from roost.technician.tools import TechnicianTools, status_text
from roost.keeper.technician import CLAUDE_INSTALL_TIMEOUT_S, CLAUDE_TASK_MAX_CHARS
from team_helpers import make_bot

_ALL = frozenset(CATALOG)
_MODES = ("ask", "auto_edit", "plan")
_CARD_TOOLS = ("connect_claude_code", "sign_out_claude_code")
_CALLS = {"connect_claude_code": {"why": "You asked me to fix the site's tests"}, "sign_out_claude_code": {},
          "claude_code": {"task": "Fix the failing tests in site/", "folder": "site"}, "claude_code_status": {},
          "start_job": {"command": "npm run build"}}


def _judge(name, *, mode="auto_edit", tainted=False, cards=True, owner_chat=False):
    state = ApprovalState(mode=mode, ask_topics=frozenset(), cards=cards)
    ctx = GateContext(allowed=_ALL, tainted=tainted, approval=state, owner_chat=owner_chat)
    return judge(CATALOG[name], name, _CALLS[name], ctx)


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def world(cfg):
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Scout")
    bots, desks, events = BotStore(cfg), DeskFactory(cfg), EventHub(cfg)
    limits = ProgramLimits()
    internet = WorkspaceInternet(bots, desks.for_bot, limits.lock, events)
    tools = TechnicianTools(bots, desks.for_bot, internet, limits, WorkspaceMarks(cfg))
    ctx = RecordContext(user_id=user.id, bot_id=bot.id, tainted=False, thread_id=None, run_id="run-1")
    return tools, desks.for_bot(bot.id, bot.computer), ctx, bots


async def _connected(world, *, signed_in=True):
    tools, desk, ctx, _ = world
    await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    desk.claude_signed_in = signed_in
    return tools, desk, ctx


# --- the gate ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", _CARD_TOOLS)
@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("tainted", [False, True])
def test_connect_always_asks_even_in_auto_edit(name, mode, tainted):
    assert CATALOG[name].asks_always and CATALOG[name].kind == "write_change"
    verdict = _judge(name, mode=mode, tainted=tainted)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")
    assert _judge(name, cards=False).decision == "never"
    state = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True)
    assert floor.hard_floor(name, _CALLS[name], state) == "claude_code"
    assert topics.topic_of(name) == "programs" and name in topics.ASK_WHEN_TAINTED_TOOLS


@pytest.mark.parametrize("mode", _MODES)
def test_claude_code_runs_in_a_clean_run(mode):
    assert CATALOG["claude_code"].sandbox and CATALOG["claude_code"].kind == "write_create"
    verdict = _judge("claude_code", mode=mode)
    assert (verdict.decision, verdict.reason) == ("do", "allowed")
    assert topics.topic_of("claude_code") == "programs"


@pytest.mark.parametrize("mode", _MODES)
def test_claude_code_asks_in_a_tainted_routine_run(mode):
    verdict = _judge("claude_code", mode=mode, tainted=True)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")
    assert _judge("claude_code", tainted=True, cards=False).decision == "never"
    for name in ("claude_code", "start_job"):   # the same rule as start_job's
        assert _judge(name, tainted=True, mode=mode).decision == "ask"


def test_claude_code_asks_in_a_tainted_owner_chat_run(monkeypatch):
    """Final fix I3 (conservative, owner told): coder holds the login and has full internet, so a run that read
    outside content asks even in your own chat, where start_job runs. Smart reviewer 2 (A10) sends it to the
    owner-chat reviewer in your own chat instead; ``ROOST_OWNER_CHAT_REVIEWER=off`` brings back the card."""
    verdict = _judge("claude_code", tainted=True, owner_chat=True)
    assert (verdict.decision, verdict.reason) == ("do", "owner_chat_review")
    monkeypatch.setenv("ROOST_OWNER_CHAT_REVIEWER", "off")
    verdict = _judge("claude_code", tainted=True, owner_chat=True)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")
    assert _judge("start_job", tainted=True, owner_chat=True).decision == "do"


def test_claude_code_runs_in_a_clean_owner_chat_run():
    verdict = _judge("claude_code", owner_chat=True)
    assert (verdict.decision, verdict.reason) == ("do", "allowed")


def test_status_is_a_read_and_every_bot_has_the_four_tools_in_the_programs_group():
    assert CATALOG["claude_code_status"].kind == "read" and _judge("claude_code_status", tainted=True).decision == "do"
    assert TECHNICIAN_TOOLS <= EVERY_BOT_TOOLS
    assert all(group_of(name) == "programs" for name in TECHNICIAN_TOOLS)
    assert helper_tool_names(EVERY_BOT_TOOLS) & TECHNICIAN_TOOLS == {"claude_code_status"}


def test_the_keeper_calls_wait_longer_than_an_install():
    assert KEEPER_CLAUDE_REQUEST_TIMEOUT_S > CLAUDE_INSTALL_TIMEOUT_S
    # Final fix M1: a connect's whole worst case (the volume, the box's remove and run, the install, the checks)
    # stays under the client's wait.
    assert KEEPER_CLAUDE_REQUEST_TIMEOUT_S == 600


# --- connect --------------------------------------------------------------------------------------------------

async def test_connect_card_names_the_bot_and_never_runs_from_run(world):
    tools, desk, ctx, _ = world
    pending = await tools.prepare("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert pending.title == "Connect Claude Code to Scout"
    assert pending.detail == texts.CONNECT_DETAIL.format(bot="Scout") and "never sees your login" in pending.detail
    assert (pending.floor, pending.topic, pending.tainted_basis) == ("claude_code", "programs", False)
    assert with_rows(pending) is not None
    assert "Allow" in (await tools.run("connect_claude_code", _CALLS["connect_claude_code"], ctx)).text
    assert desk.workspace_calls == ()
    assert isinstance(await tools.prepare("connect_claude_code", {"why": ""}, ctx), str)


async def test_connect_turns_internet_on_then_connects(world):
    tools, desk, ctx, bots = world
    outcome = await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert desk.workspace_calls == ("internet:on", "claude_connect")
    assert not outcome.failed and outcome.text == texts.CONNECTED_TEXT.format(bot_id=ctx.bot_id)
    assert "make technician-login BOT=" + ctx.bot_id in outcome.text
    assert (await bots.get(ctx.user_id, ctx.bot_id)).workspace_internet


async def test_connect_with_internet_already_on_only_connects(world):
    tools, desk, ctx, bots = world
    await bots.set_workspace_internet(ctx.user_id, ctx.bot_id, True)
    desk.workspace_internet = True
    await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert desk.workspace_calls == ("claude_connect",)


async def test_connect_turns_internet_on_again_when_the_keeper_lost_it(world):
    tools, desk, ctx, bots = world
    await bots.set_workspace_internet(ctx.user_id, ctx.bot_id, True)   # stored on, the box says off
    outcome = await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert desk.workspace_calls == ("claude_connect", "internet:on", "claude_connect") and not outcome.failed


async def test_connect_says_when_the_install_failed_or_it_is_signed_in_already(world):
    tools, desk, ctx, _ = world
    desk.claude_install_fails = True
    outcome = await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert outcome.failed and outcome.text == texts.INSTALL_FAILED_TEXT
    desk.claude_install_fails, desk.claude_signed_in = False, True
    outcome = await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert outcome.text == texts.ALREADY_SIGNED_IN_TEXT


async def test_a_tainted_card_yes_still_connects(world, cfg):
    tools, desk, ctx, _ = world
    pending = with_rows(await tools.prepare("connect_claude_code", _CALLS["connect_claude_code"], ctx))
    card = ApprovalCard(id="c1", user_id=ctx.user_id, bot_id=ctx.bot_id, thread_id="t1", work_item_id=None,
                        kind="ask", state="open", steps=(pending,), request="", tainted=True, session_offer=False,
                        answer_item_id=None, created_at="", closed_at=None)
    approved = ApprovedCalls(DomainTools((tools,)), Gate(cfg), TalkStore(cfg), EventHub(cfg))
    outcome = await approved.run(ctx.user_id, card, pending)
    assert outcome.ok and desk.claude_installed


async def test_an_unreachable_workspace_says_so(world):
    tools, desk, ctx, _ = world
    desk.force_unavailable = True
    outcome = await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], ctx)
    assert outcome.failed and outcome.text == UNAVAILABLE_TEXT
    assert (await tools.run("claude_code_status", {}, ctx)).text == UNAVAILABLE_TEXT


async def test_another_users_bot_gets_no_card_and_nothing_runs(world, cfg):
    tools, desk, ctx, _ = world
    bob = (await register_user(cfg, "bob", "pw-123456")).id
    stranger = RecordContext(user_id=bob, bot_id=ctx.bot_id, tainted=False)
    assert isinstance(await tools.prepare("connect_claude_code", _CALLS["connect_claude_code"], stranger), str)
    assert (await tools.execute("connect_claude_code", _CALLS["connect_claude_code"], stranger)).failed
    assert (await tools.execute("sign_out_claude_code", {}, stranger)).failed
    assert desk.workspace_calls == ()


# --- claude_code ----------------------------------------------------------------------------------------------

async def test_claude_code_starts_a_coder_job(world):
    tools, desk, ctx = await _connected(world)
    outcome = await tools.run("claude_code", _CALLS["claude_code"], ctx)
    assert outcome.text == texts.STARTED_TEXT.format(job_id="j1", folder="site")
    assert desk.claude_tasks == (("site", "Fix the failing tests in site/"),) and desk.jobs[0]["user"] == "coder"


async def test_claude_code_before_connecting_says_to_ask(world):
    tools, desk, ctx, _ = world
    outcome = await tools.run("claude_code", _CALLS["claude_code"], ctx)
    assert outcome.text == texts.NOT_CONNECTED_TEXT and desk.jobs == ()


async def test_claude_code_past_the_job_limit_says_so(world):
    tools, desk, ctx = await _connected(world)
    for n in range(3):
        await desk.start_job(f"sleep {n}")
    assert (await tools.run("claude_code", _CALLS["claude_code"], ctx)).text == job_texts.TOO_MANY_TEXT


@pytest.mark.parametrize("folder", ["../etc", "/etc", ".hidden", "a/../../b", "a/.git", "", "a b", "../x", ".claude",
                                    "a/../b"])
async def test_claude_code_refuses_bad_folders(world, folder):
    tools, desk, ctx = await _connected(world)
    arguments = {**_CALLS["claude_code"], "folder": folder}
    assert (await tools.run("claude_code", arguments, ctx)).text == texts.BAD_ARGS_TEXT
    assert isinstance(await tools.prepare("claude_code", arguments, ctx), str)
    assert (await tools.execute("claude_code", arguments, ctx)).failed
    assert desk.claude_tasks == ()


@pytest.mark.parametrize("task", ["", "   ", "x" * (CLAUDE_TASK_MAX_CHARS + 1), 7])
async def test_claude_code_refuses_a_bad_task(world, task):
    tools, desk, ctx = await _connected(world)
    out = await tools.run("claude_code", {"task": task, "folder": "site"}, ctx)
    assert out.text == texts.BAD_ARGS_TEXT and desk.claude_tasks == ()


async def test_a_tainted_card_for_claude_code_shows_the_job_and_marks_the_workspace(world, cfg):
    tools, desk, ctx = await _connected(world)
    tainted = RecordContext(user_id=ctx.user_id, bot_id=ctx.bot_id, tainted=True, run_id="run-2")
    pending = await tools.prepare("claude_code", _CALLS["claude_code"], tainted)
    assert pending.title.startswith("Give Claude Code a job in site:") and pending.tainted_basis
    assert pending.topic == "programs" and pending.floor is None
    outcome = await tools.execute("claude_code", _CALLS["claude_code"], tainted)
    assert not outcome.failed and await WorkspaceMarks(cfg).marked(ctx.user_id, ctx.bot_id)


# --- status and sign out -------------------------------------------------------------------------------------

@pytest.mark.parametrize("state,expected", [
    ({"installed": False, "signed_in": False}, "NOT_CONNECTED_TEXT"),
    ({"installed": True, "signed_in": False}, "NOT_SIGNED_IN_TEXT"),
    ({"installed": True, "signed_in": True}, "READY_TEXT"),
    ({"installed": "yes", "signed_in": 1}, "NOT_CONNECTED_TEXT"),
    ({}, "NOT_CONNECTED_TEXT"),
])
def test_status_text_never_holds_more_than_two_facts(state, expected):
    leaky = {**state, "email": "owner@example.com", "organization": "Acme", "token": "sk-ant-secret"}
    text = status_text(leaky, "bot-1")
    assert text == getattr(texts, expected).format(bot_id="bot-1")
    assert not any(word in text for word in ("owner@example.com", "Acme", "sk-ant"))


async def test_status_after_connecting_tells_the_bot_to_ask_for_the_sign_in(world):
    tools, desk, ctx = await _connected(world, signed_in=False)
    outcome = await tools.run("claude_code_status", {}, ctx)
    assert outcome.text == texts.NOT_SIGNED_IN_TEXT.format(bot_id=ctx.bot_id) and not outcome.tainted
    assert "make technician-login" in outcome.text
    desk.claude_signed_in = True
    assert (await tools.run("claude_code_status", {}, ctx)).text == texts.READY_TEXT.format(bot_id=ctx.bot_id)


async def test_sign_out_card_says_the_jobs_stop_and_yes_signs_out(world):
    tools, desk, ctx = await _connected(world)
    await tools.run("claude_code", _CALLS["claude_code"], ctx)
    pending = await tools.prepare("sign_out_claude_code", {}, ctx)
    assert pending.title == "Sign out Claude Code from Scout" and "every background job" in pending.detail
    assert pending.floor == "claude_code"
    assert "Allow" in (await tools.run("sign_out_claude_code", {}, ctx)).text and desk.claude_installed
    outcome = await tools.execute("sign_out_claude_code", {}, ctx)
    assert outcome.text == texts.SIGNED_OUT_TEXT and desk.jobs == () and not desk.claude_installed
    assert (await tools.run("claude_code", _CALLS["claude_code"], ctx)).text == texts.NOT_CONNECTED_TEXT


async def test_the_activity_words_name_each_tool(world):
    tools = world[0]
    assert {tools.activity(name) for name in TECHNICIAN_TOOLS} == {
        "connecting Claude Code", "giving Claude Code a job", "checking Claude Code", "signing out Claude Code"}


async def test_a_desk_error_in_sign_out_is_said_plainly(world):
    tools, desk, ctx, _ = world
    desk.force_unavailable = True
    outcome = await tools.execute("sign_out_claude_code", {}, ctx)
    assert outcome.failed and outcome.text == UNAVAILABLE_TEXT
    with pytest.raises(DeskUnavailable):
        await desk.claude_status()
