"""The owner-chat reviewer through the gate and the tool runner (smart reviewer 2, Task 6).

In your own chat, an app or a tainted Claude Code job you asked for runs after the bot's own model
says your words fit: exactly the step its Ask card would show, through ``execute`` (never ``run`` with the model's raw
arguments), audited ``owner_chat_review`` and marked "(auto-checked)". Anything else shows the same Ask card as today,
and a ``do`` with no step never runs. A connector write always keeps its card (owner rule: paying always asks)."""

from __future__ import annotations

import sqlite3
from typing import Any, AsyncIterator

import httpx
import pytest

from roost.approvals.models import ApprovalState, PendingCall
from roost.approvals.texts import NOT_ASKABLE_TEXT, PARKED_TEXT
from roost.apps.keeper import FakeApps
from roost.apps.service import AppService
from roost.apps.store import AppStore
from roost.apps.tools import AppTools
from roost.auto_review.constants import AUTO_REVIEW_MARK
from roost.bots.models import BotPatch
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.connectors import texts as conn_texts
from roost.connectors.http import ConnectorClient
from roost.connectors.limits import RunCounter
from roost.connectors.models import ConnectorDraft
from roost.connectors.service import ConnectorService
from roost.connectors.store import ConnectorStore
from roost.connectors.tools import ConnectorTools
from roost.db.connection import get_db_path, init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_worker import ScriptedWorker
from roost.llm.types import ModelEvent, ModelRequest, ToolCallRequested, TurnDone
from roost.owner_review.constants import OWNER_REVIEW_PER_RUN_MAX
from roost.owner_review.guard import OwnerReviewGuard
from roost.owner_review.run import DIDNT_RUN_TEXT, run_reviewed
from roost.programs.internet import WorkspaceInternet
from roost.programs.marks import WorkspaceMarks
from roost.programs.tools import CAP_TEXT, ProgramLimits
from roost.talk.domain_tools import DomainTools, RecordContext
from roost.talk.gate import Gate, GateContext, Verdict
from roost.talk.run_steps import RunSteps
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_runner import ToolRunner
from roost.technician import texts as tech_texts
from roost.technician.tools import TechnicianTools
from team_helpers import make_bot

INSTALL = {"package": "gimp", "why": "Edit the team logo"}


class Broken:
    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        raise RuntimeError("SECRET-WORKER-WORDS")
        yield TurnDone("end_turn")   # pragma: no cover


class Recording(DomainTools):
    """Records which path ran a call: ``run`` (the model's arguments) or ``execute`` (a stored step)."""

    def __init__(self, handlers) -> None:
        super().__init__(handlers)
        self.ran: list[tuple[str, str, dict[str, Any]]] = []

    async def run(self, name, arguments, ctx):
        self.ran = [*self.ran, ("run", name, dict(arguments))]
        return await super().run(name, arguments, ctx)

    async def execute(self, name, resolved, ctx):
        self.ran = [*self.ran, ("execute", name, dict(resolved))]
        return await super().execute(name, resolved, ctx)


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def ids(cfg):
    user_id = (await register_user(cfg, "alice", "pw-123456")).id
    bot = await make_bot(cfg, user_id, "Scout")
    await BotStore(cfg).update(user_id, bot.id, BotPatch(computer="linux"))
    return user_id, bot.id


def _words(*said: str):
    async def read() -> tuple[str, ...]:
        return said
    return read


def _runner(cfg, ids, domain, *, words=("Please install gimp for the logo",), worker=None, tainted=True,
            events=None, gate=None):
    user_id, bot_id = ids
    events = events or EventHub(cfg)
    run_steps = RunSteps(events, user_id=user_id, bot_id=bot_id, thread_id="t1", run_id="run-1")
    return ToolRunner(
        user_id=user_id, bot_id=bot_id, desk=DeskFactory(cfg).for_bot(bot_id, "linux"),
        gate=gate or Gate(cfg, owner_review=OwnerReviewGuard(worker or ScriptedWorker())),
        activity=ActivityBoard(), events=events, allowed=frozenset(CATALOG), tainted=tainted, domain=domain,
        approval=ApprovalState("auto_edit", frozenset(), True), cards=True, thread_id="t1", run_id="run-1",
        user_started=True, owner=_words(*words), run_steps=run_steps)


def _apps(cfg) -> tuple[AppTools, FakeApps]:
    keeper = FakeApps()
    service = AppService(cfg, AppStore(cfg), keeper, BotStore(cfg), DeskFactory(cfg))
    return AppTools(service), keeper


def _call(name: str, arguments: dict[str, Any]) -> ToolCallRequested:
    return ToolCallRequested(id=f"c-{name}", name=name, arguments=arguments)


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


def _done_lines(frames: list[dict]) -> list[str]:
    return [f["line"] for f in frames if f.get("type") == "run_step" and f.get("state") == "done"]


async def test_install_app_you_asked_for_installs_with_auto_checked_and_audit_owner_chat_review(cfg, ids):
    tools, keeper = _apps(cfg)
    domain = Recording((tools,))
    frames: list[dict] = []
    events = EventHub(cfg)
    events.add_listener(lambda _user, frame: frames.append(frame))
    runner = _runner(cfg, ids, domain, events=events)
    text = await runner.run(_call("install_app", INSTALL))
    assert keeper.installed == {ids[1]: {"gimp"}}
    assert runner.parked is None and text != PARKED_TEXT
    assert ("install_app", "do", "owner_chat_review") in _audit(cfg)
    assert [r[0] for r in domain.ran] == ["execute"] and domain.ran[0][2] == INSTALL
    assert _done_lines(frames)[-1].endswith(f" {AUTO_REVIEW_MARK}")


async def test_install_app_you_didnt_ask_for_shows_the_same_ask_card(cfg, ids):
    tools, keeper = _apps(cfg)
    runner = _runner(cfg, ids, DomainTools((tools,)), words=("How is the weather today?",))
    text = await runner.run(_call("install_app", INSTALL))
    assert text == PARKED_TEXT and keeper.installed == {}
    parked = runner.parked
    assert parked is not None and parked.tool == "install_app" and parked.floor == "install_app"
    assert dict(parked.arguments) == INSTALL and parked.title == "Scout wants to install gimp"
    assert _audit(cfg) == [("install_app", "ask", "hard_floor")]


class Net:
    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return httpx.Response(200, json={"ok": True})

    async def resolve(self, host: str) -> list[str]:
        return ["93.184.216.34"]

    def client(self) -> ConnectorClient:
        return ConnectorClient(client_factory=lambda _pin: httpx.AsyncClient(transport=httpx.MockTransport(self.handler)),
                               resolver=self.resolve)


async def test_a_connector_write_you_asked_for_still_shows_its_card(cfg, ids):
    user_id, _ = ids
    service = ConnectorService(ConnectorStore(cfg), BotStore(cfg))
    await service.add(user_id, ConnectorDraft(name="Search", purpose="sites", secret="k" * 24,
                                              base_url="https://api.example.com/v1"))
    net = Net()
    domain = Recording((ConnectorTools(service, net.client()),))
    raw = {"connector": "search", "method": "POST", "path": "/sites", "json_body": {"name": "blog"}}
    for tainted in (False, True):
        runner = _runner(cfg, ids, domain, words=("Post my new blog site to Search",), tainted=tainted)
        assert await runner.run(_call("use_connector", raw)) == PARKED_TEXT
        assert runner.parked is not None and runner.parked.tool == "use_connector"
    assert net.seen == [] and domain.ran == []
    assert [r[2] for r in _audit(cfg)] == ["hard_floor", "hard_floor"]


async def test_tainted_claude_code_you_asked_for_starts_its_job(cfg, ids):
    user_id, bot_id = ids
    bots, desks, events = BotStore(cfg), DeskFactory(cfg), EventHub(cfg)
    limits = ProgramLimits()
    tools = TechnicianTools(bots, desks.for_bot, WorkspaceInternet(bots, desks.for_bot, limits.lock, events), limits,
                            WorkspaceMarks(cfg))
    ctx = RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None, run_id="run-0")
    await tools.execute("connect_claude_code", {"why": "set up"}, ctx)
    desk = desks.for_bot(bot_id, "linux")
    desk.claude_signed_in = True
    call = _call("claude_code", {"task": "Fix the failing tests", "folder": "site"})
    runner = _runner(cfg, ids, DomainTools((tools,)), words=("Please fix the failing tests in site",))
    text = await runner.run(call)
    assert text == tech_texts.STARTED_TEXT.format(job_id="j1", folder="site")
    assert desk.claude_tasks == (("site", "Fix the failing tests"),)
    assert ("claude_code", "do", "owner_chat_review") in _audit(cfg)
    other = _runner(cfg, ids, DomainTools((tools,)), words=("Thanks!",))
    assert await other.run(call) == PARKED_TEXT and len(desk.claude_tasks) == 1


class NoStep:
    """A broken guard that lets a call through with no step: the tool runner must never run it."""

    async def confirm(self, verdict: Verdict, name: str, ctx: GateContext, source) -> Verdict:
        return verdict


async def test_a_failing_check_is_the_card(cfg, ids, caplog):
    tools, keeper = _apps(cfg)

    async def broken_words() -> tuple[str, ...]:
        raise RuntimeError("SECRET-SOURCE-WORDS")

    failing = _runner(cfg, ids, DomainTools((tools,)), worker=Broken())
    assert await failing.run(_call("install_app", INSTALL)) == PARKED_TEXT
    sourceless = _runner(cfg, ids, DomainTools((tools,)))
    sourceless._owner = broken_words
    assert await sourceless.run(_call("install_app", INSTALL)) == PARKED_TEXT
    assert keeper.installed == {} and failing.parked is not None and sourceless.parked is not None
    assert [r[2] for r in _audit(cfg)] == ["hard_floor", "hard_floor"]
    assert "SECRET" not in caplog.text
    stepless = _runner(cfg, ids, DomainTools((tools,)), gate=Gate(cfg, owner_review=NoStep()))   # type: ignore[arg-type]
    assert await stepless.run(_call("install_app", INSTALL)) == NOT_ASKABLE_TEXT
    assert keeper.installed == {} and stepless.parked is None


# --- per-run caps and repeats (review fixes) --------------------------------------------------------------------

async def _search(cfg, user_id: str) -> ConnectorService:
    service = ConnectorService(ConnectorStore(cfg), BotStore(cfg))
    await service.add(user_id, ConnectorDraft(name="Search", purpose="sites", secret="k" * 24,
                                              base_url="https://api.example.com/v1"))
    return service


def _post(path: str) -> ToolCallRequested:
    return _call("use_connector", {"connector": "search", "method": "POST", "path": path, "json_body": {"n": 1}})


async def test_a_stored_connector_write_in_a_run_counts_toward_the_runs_cap_and_a_cards_yes_does_not(cfg, ids):
    user_id, bot_id = ids
    service, net = await _search(cfg, user_id), Net()
    tools = ConnectorTools(service, net.client(), RunCounter(limit=1))
    connector = (await service.for_bot(user_id, bot_id))[0]
    run_ctx = RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None, run_id="run-9")
    stored = {"connector_id": connector.id, "method": "POST", "path": "/a"}
    assert not (await tools.execute("use_connector", stored, run_ctx)).failed
    assert (await tools.execute("use_connector", {**stored, "path": "/b"}, run_ctx)).text == conn_texts.RUN_CAP
    assert len(net.seen) == 1
    yes = RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None)    # a card's Yes: no run id
    assert not (await tools.execute("use_connector", {**stored, "path": "/c"}, yes)).failed and len(net.seen) == 2


async def test_a_reviewed_claude_code_job_counts_toward_the_runs_cap_once(cfg, ids, monkeypatch):
    from roost.programs import tools as program_tools
    monkeypatch.setattr(program_tools, "PROGRAM_CALLS_PER_RUN", 1)
    user_id, bot_id = ids
    bots, desks, events = BotStore(cfg), DeskFactory(cfg), EventHub(cfg)
    limits = ProgramLimits()
    tools = TechnicianTools(bots, desks.for_bot, WorkspaceInternet(bots, desks.for_bot, limits.lock, events), limits,
                            WorkspaceMarks(cfg))
    await tools.execute("connect_claude_code", {"why": "set up"},
                        RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None))
    desks.for_bot(bot_id, "linux").claude_signed_in = True
    job = {"task": "Fix the failing tests", "folder": "site"}
    run_ctx = RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None, run_id="run-9")
    assert (await tools.run("claude_code", job, run_ctx)).text.startswith("Started")     # counted once, not twice
    capped = await tools.execute("claude_code", job, run_ctx)
    assert capped.text == CAP_TEXT and capped.failed
    yes = RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None)
    assert (await tools.execute("claude_code", job, yes)).text.startswith("Started")       # a card's Yes: no cap


async def test_after_the_per_run_cap_a_reviewed_call_gets_the_card(cfg, ids):
    tools, keeper = _apps(cfg)
    packages = ("gimp", "inkscape", "vlc", "htop")
    runner = _runner(cfg, ids, DomainTools((tools,)), words=(f"Please set up {' '.join(packages)}",))
    texts = [await runner.run(_call("install_app", {"package": p, "why": "Needed"})) for p in packages]
    assert texts[-1] == PARKED_TEXT and PARKED_TEXT not in texts[:OWNER_REVIEW_PER_RUN_MAX]
    assert keeper.installed[ids[1]] == set(packages[:OWNER_REVIEW_PER_RUN_MAX])
    assert runner.parked is not None and runner.parked.arguments["package"] == "htop"


async def test_the_same_call_twice_in_a_run_gets_the_card(cfg, ids):
    user_id, bot_id = ids
    bots, desks, events = BotStore(cfg), DeskFactory(cfg), EventHub(cfg)
    limits = ProgramLimits()
    tools = TechnicianTools(bots, desks.for_bot, WorkspaceInternet(bots, desks.for_bot, limits.lock, events), limits,
                            WorkspaceMarks(cfg))
    await tools.execute("connect_claude_code", {"why": "set up"},
                        RecordContext(user_id=user_id, bot_id=bot_id, tainted=False, thread_id=None))
    desk = desks.for_bot(bot_id, "linux")
    desk.claude_signed_in = True
    call = _call("claude_code", {"task": "Fix the failing tests", "folder": "site"})
    runner = _runner(cfg, ids, DomainTools((tools,)), words=("Please fix the failing tests in site",))
    assert await runner.run(call) != PARKED_TEXT
    assert await runner.run(call) == PARKED_TEXT and len(desk.claude_tasks) == 1


class Raising(DomainTools):
    async def execute(self, name, resolved, ctx):
        raise RuntimeError("SECRET-HANDLER-WORDS /Users/me/private.txt")


async def test_a_step_that_raises_or_has_no_handler_didnt_run_with_no_mark(cfg, ids, caplog):
    tools, _ = _apps(cfg)
    frames: list[dict] = []
    events = EventHub(cfg)
    events.add_listener(lambda _user, frame: frames.append(frame))
    runner = _runner(cfg, ids, Raising((tools,)), events=events)
    assert await runner.run(_call("install_app", INSTALL)) == DIDNT_RUN_TEXT
    assert AUTO_REVIEW_MARK not in _done_lines(frames)[-1]
    assert "RuntimeError" in caplog.text and "SECRET" not in caplog.text and "private.txt" not in caplog.text
    step = PendingCall(tool="install_app", arguments=INSTALL, topic="programs", title="x")
    ctx = RecordContext(user_id=ids[0], bot_id=ids[1], tainted=False, thread_id=None)
    outcome = await run_reviewed(DomainTools(()), step, ctx)
    assert (outcome.text, outcome.failed) == (DIDNT_RUN_TEXT, True)
