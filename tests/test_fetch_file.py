"""fetch_file (get it and send it to me, task 2): a bot downloads one file you asked for and sends it to you in the
chat, as a bot message with the file on it. In your own chat the owner-chat reviewer judges it against your words;
anything else is the Ask card. The desk is the FakeDesk (``serve_file``) and every model is scripted."""

from __future__ import annotations

import io
import sqlite3
import zipfile
from typing import Any, AsyncIterator

import pytest

from roost.approvals.models import ApprovalState, PendingCall
from roost.approvals.texts import PARKED_TEXT
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.fetch_file import texts
from roost.fetch_file.tools import FileFetchTools
from roost.files.store import ChatFileStore
from roost.gateway.auth import register_user
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.owner_review.guard import OwnerReviewGuard
from roost.talk.domain_tools import DomainTools, RecordContext, build_domain_tools
from roost.talk.gate import Gate
from roost.talk.run_steps import RunSteps
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_runner import ToolRunner
from team_helpers import make_bot

URL = "https://example.com/files/report.pdf"
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


class Reviewer:
    """A scripted owner-chat reviewer: answers ``reply`` and keeps what it was asked."""

    def __init__(self, reply: str) -> None:
        self.reply, self.seen = reply, []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.seen.append("\n".join(t.text for t in request.turns))
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


class World:
    def __init__(self, cfg, user, bot, thread, desks, events) -> None:
        self.cfg, self.user, self.bot, self.thread, self.desks, self.events = cfg, user, bot, thread, desks, events
        self.frames: list[dict] = []
        events.add_listener(lambda _user, frame: self.frames.append(frame))
        self.tools = FileFetchTools(BotStore(cfg), desks.for_bot, TalkStore(cfg), ChatFileStore(cfg), events)
        self.domain = DomainTools((self.tools,))

    @property
    def desk(self):
        return self.desks.for_bot(self.bot.id, self.bot.computer)

    def ctx(self, **over: Any) -> RecordContext:
        fields: dict[str, Any] = dict(user_id=self.user.id, bot_id=self.bot.id, tainted=False,
                                      thread_id=self.thread.id, run_id="run-1")
        fields.update(over)
        return RecordContext(**fields)

    async def bot_files(self):
        return await ChatFileStore(self.cfg).bot_files(self.user.id, self.thread.id, 50)


async def _world() -> World:
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    return World(cfg, user, bot, thread, DeskFactory(cfg), EventHub(cfg))


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


async def _runner(world: World, reviewer: Reviewer, words: tuple[str, ...], *, ask_topics=frozenset(),
                  tainted: bool = False) -> ToolRunner:
    talk = TalkStore(world.cfg)
    for said in words:
        await talk.add_message(world.user.id, world.thread.id, "user", said)

    async def owner() -> tuple[str, ...]:
        return words

    run_steps = RunSteps(world.events, user_id=world.user.id, bot_id=world.bot.id, thread_id=world.thread.id,
                         run_id="run-1")
    return ToolRunner(
        user_id=world.user.id, bot_id=world.bot.id, desk=world.desk,
        gate=Gate(world.cfg, owner_review=OwnerReviewGuard(reviewer)), activity=ActivityBoard(), events=world.events,
        allowed=frozenset(CATALOG), tainted=tainted, domain=world.domain,
        approval=ApprovalState("auto_edit", ask_topics, True), cards=True, thread_id=world.thread.id,
        run_id="run-1", user_started=True, owner=owner, run_steps=run_steps)


def _call(arguments: dict[str, Any]) -> ToolCallRequested:
    return ToolCallRequested(id="c-fetch", name="fetch_file", arguments=arguments)


# --- your own chat ----------------------------------------------------------------------------------------------

async def test_fetch_sends_file_to_chat():
    world = await _world()
    world.desk.serve_file(URL, PDF)
    runner = await _runner(world, Reviewer("fits"), ("Please download the report from example.com",))
    text = await runner.run(_call({"url": URL}))
    [meta] = await world.bot_files()
    assert meta.source == "bot" and meta.name == "report.pdf" and meta.kind == "pdf"
    assert text == "Sent the file to the chat (PDF, 1 KB). It's file 1 in your list."
    assert "report" not in text
    assert ("fetch_file", "do", "owner_chat_review") in _audit(world.cfg)
    [frame] = [f for f in world.frames if f.get("type") == "message"]
    message = frame["message"]
    assert message["role"] == "bot" and message["body"] == "Here's the file from example.com."
    assert message["tainted"] is True and [f["id"] for f in message["files"]] == [meta.id]
    assert message["author_bot_id"] == world.bot.id and frame["thread_id"] == world.thread.id


async def test_fetch_reviewer_no_shows_card():
    world = await _world()
    world.desk.serve_file(URL, PDF)
    runner = await _runner(world, Reviewer("ask"), ("How is the weather today?",))
    assert await runner.run(_call({"url": URL, "name": "Q3 report.pdf"})) == PARKED_TEXT
    parked = runner.parked
    assert parked is not None and parked.title == "Download a file from example.com?"
    assert parked.floor == "download" and parked.topic == "files"
    assert [(r.label, r.value) for r in parked.rows] == [("Site", "example.com"), ("Link", URL),
                                                         ("Name", "Q3 report.pdf")]
    assert await world.bot_files() == () and world.desk.fetch_calls == []
    yes = RecordContext(user_id=world.user.id, bot_id=world.bot.id, tainted=False, thread_id=world.thread.id)
    outcome = await world.domain.execute("fetch_file", dict(parked.arguments), yes)
    assert not outcome.failed and world.desk.fetch_calls == [URL]
    [meta] = await world.bot_files()
    assert meta.name == "Q3 report.pdf"


async def test_fetch_ask_first_keeps_card():
    world = await _world()
    world.desk.serve_file(URL, PDF)
    reviewer = Reviewer("fits")
    runner = await _runner(world, reviewer, ("Please download the report",), ask_topics=frozenset({"files"}))
    assert await runner.run(_call({"url": URL})) == PARKED_TEXT
    assert reviewer.seen == [] and runner.parked is not None and runner.parked.tool == "fetch_file"


# --- plain refusals ---------------------------------------------------------------------------------------------

async def _refused(world: World, arguments: dict[str, Any]) -> str:
    step = await world.domain.prepare("fetch_file", arguments, world.ctx())
    if isinstance(step, str):
        return step
    assert isinstance(step, PendingCall)
    outcome = await world.domain.execute("fetch_file", dict(step.arguments), world.ctx())
    assert outcome.failed
    return outcome.text


async def test_fetch_html_page_is_refused():
    world = await _world()
    world.desk.serve_file(URL, b"\n  <!DOCTYPE HTML><html><body>Sign in</body></html>")
    assert await _refused(world, {"url": URL}) == texts.HTML_PAGE_TEXT
    world.desk.serve_file("https://example.com/a", b"<HTML><p>x</p></HTML>")
    assert await _refused(world, {"url": "https://example.com/a"}) == texts.HTML_PAGE_TEXT
    assert await world.bot_files() == ()


async def test_fetch_redirect_says_plainly():
    world = await _world()   # nothing served: the FakeDesk raises FetchFailed, as a redirect or a 404 does
    assert await _refused(world, {"url": URL}) == texts.FETCH_FAILED_TEXT
    assert await world.bot_files() == ()


async def test_fetch_too_big(monkeypatch):
    from roost.fetch_file import tools as fetch_tools
    monkeypatch.setattr(fetch_tools, "FETCH_FILE_MAX_BYTES", 10)
    world = await _world()
    world.desk.serve_file(URL, PDF)
    assert await _refused(world, {"url": URL}) == texts.TOO_BIG_TEXT
    assert await world.bot_files() == ()


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1/x.pdf", "https://user:pw@example.com/a",
                                 "javascript:alert(1)", ""])
async def test_fetch_blocked_url(url):
    world = await _world()
    assert await world.domain.prepare("fetch_file", {"url": url}, world.ctx()) == texts.BAD_LINK_TEXT
    assert await world.bot_files() == () and world.desk.fetch_calls == []


async def test_a_stored_step_is_checked_again():
    world = await _world()
    bad = {"url": "http://127.0.0.1/x.pdf", "name": "x.pdf", "site": "127.0.0.1"}
    outcome = await world.domain.execute("fetch_file", bad, world.ctx())
    assert outcome.failed and outcome.text == texts.BAD_LINK_TEXT and world.desk.fetch_calls == []
    forged = await world.domain.execute("fetch_file", {"url": URL, "name": "x", "site": "x", "more": 1}, world.ctx())
    assert forged.failed and world.desk.fetch_calls == []


async def test_a_direct_run_never_downloads():
    world = await _world()
    world.desk.serve_file(URL, PDF)
    outcome = await world.domain.run("fetch_file", {"url": URL}, world.ctx())
    assert outcome.failed and outcome.text == texts.ASK_ONLY_TEXT and world.desk.fetch_calls == []


# --- names, kinds and numbers -----------------------------------------------------------------------------------

def _docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml", "<w/>")
    return buf.getvalue()


async def test_names_come_from_the_name_the_link_or_file():
    world = await _world()
    world.desk.serve_file("https://example.com/", b"just bytes")
    world.desk.serve_file("https://example.com/dl/Contract%20v2.docx?x=1", _docx())
    root = await world.domain.prepare("fetch_file", {"url": "https://example.com/"}, world.ctx())
    named = await world.domain.prepare("fetch_file", {"url": "https://example.com/dl/Contract%20v2.docx?x=1"},
                                       world.ctx())
    cleaned = await world.domain.prepare("fetch_file", {"url": URL, "name": "../../a/b\\c.pdf"}, world.ctx())
    assert isinstance(root, PendingCall) and root.arguments["name"] == "file"
    assert isinstance(named, PendingCall) and named.arguments["name"] == "Contract v2.docx"
    assert isinstance(cleaned, PendingCall) and "/" not in cleaned.arguments["name"]
    assert "\\" not in cleaned.arguments["name"]
    out = await world.domain.execute("fetch_file", dict(root.arguments), world.ctx())
    assert out.text == "Sent the file to the chat (Unknown type, 1 KB). It's file 1 in your list."
    out = await world.domain.execute("fetch_file", dict(named.arguments), world.ctx())
    assert out.text.startswith("Sent the file to the chat (Word, ") and out.text.endswith("It's file 2 in your list.")
    kinds = [f.kind for f in await world.bot_files()]
    assert kinds == ["other", "docx"]


async def test_fetch_with_no_chat_is_refused():
    world = await _world()
    world.desk.serve_file(URL, PDF)
    step = await world.domain.prepare("fetch_file", {"url": URL}, world.ctx())
    assert isinstance(step, PendingCall)
    outcome = await world.domain.execute("fetch_file", dict(step.arguments), world.ctx(thread_id=None))
    assert outcome.failed and outcome.text == texts.NO_CHAT_TEXT and world.desk.fetch_calls == []


async def test_fetch_per_run_cap():
    world = await _world()
    world.desk.serve_file(URL, PDF)
    step = await world.domain.prepare("fetch_file", {"url": URL}, world.ctx())
    assert isinstance(step, PendingCall)
    for _ in range(5):
        assert not (await world.domain.execute("fetch_file", dict(step.arguments), world.ctx())).failed
    sixth = await world.domain.execute("fetch_file", dict(step.arguments), world.ctx())
    assert sixth.failed and sixth.text == texts.RUN_CAP_TEXT
    assert await world.domain.prepare("fetch_file", {"url": URL}, world.ctx()) == texts.RUN_CAP_TEXT
    assert len(world.desk.fetch_calls) == 5
    yes = await world.domain.execute("fetch_file", dict(step.arguments), world.ctx(run_id=None))   # a card's Yes
    assert not yes.failed and len(world.desk.fetch_calls) == 6


async def test_every_bot_has_it_through_the_domain_tools():
    cfg = load_config()
    await init_db(cfg)
    domain = build_domain_tools(cfg, EventHub(cfg))
    assert domain.handles("fetch_file") and domain.activity("fetch_file") == "downloading a file"
