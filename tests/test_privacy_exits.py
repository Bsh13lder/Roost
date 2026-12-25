"""Private names, task 7: a web search or a page that carries a hidden private value asks first.

The privacy pass hides private names from the model and puts them back into tool arguments, so a search for
"⟦person 1⟧ lawyer" would send the real name to a search engine. After ``judge`` says ``do``, the gate checks the
exit tools (``web_search``, ``fetch_text``, ``open_page``) for a hidden value: your own chat runs it when your own
words name it and otherwise shows a card; a routine or chain goes to the reviewer; anything else is never."""

from __future__ import annotations

import sqlite3
from typing import Any, AsyncIterator

import pytest

from roost.approvals.models import ApprovalState
from roost.bots.status import ActivityBoard
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.privacy import sources as privacy_sources
from roost.privacy.constants import EXIT_TOOLS, HIDDEN_EXIT_TEXT
from roost.privacy.exits import exit_step, hidden_in, hidden_source
from roost.privacy.mask import Mask
from roost.privacy.names import ListedName
from roost.routine_review.constants import ROUTINE_REVIEWER_ENV
from roost.routine_review.guard import RoutineReviewGuard
from roost.standing.models import StandingState
from roost.talk.domain_tools import build_domain_tools
from roost.talk.gate import Gate, GateContext
from roost.talk.run_steps import RunSteps
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_runner import ToolRunner
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT, PARKED_TEXT
from team_helpers import make_bot

_ALL = frozenset(CATALOG)
MARIA = "María López"


class Saying:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


class FakeSources:
    """The process's privacy sources: two listed people and a chat map with an old guessed (found) person; since the
    final review a found name is not private, so Jon Arana is listed here."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.reads = 0

    async def names(self, user_id: str) -> tuple[ListedName, ...]:
        self.reads += 1
        if self.fail:
            raise RuntimeError("SECRET-NAME-STORE")
        return (ListedName("n1", "person", MARIA, ("Mari López",)), ListedName("n2", "person", "Jon Arana", ()))

    async def thread_map(self, user_id: str, thread_id: str) -> Mask:
        if self.fail:
            raise RuntimeError("SECRET-NAME-STORE")
        return Mask(by_key=(("person:jon arana", "⟦person 1⟧"), ("address:calle mayor 12", "⟦address 1⟧")),
                    by_placeholder=(("⟦person 1⟧", "Jon Arana"), ("⟦address 1⟧", "Calle Mayor 12")),
                    found=("person:jon arana",))

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None:
        return None

    async def detector(self, user_id: str):
        return None


def _values(*values: str):
    async def read() -> tuple[str, ...]:
        return values
    return read


def _words(*words: str):
    async def read() -> tuple[str, ...]:
        return words
    return read


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def _user(cfg) -> str:
    return (await register_user(cfg, "alice", "pw-123456")).id


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


def _owner_ctx(*, cards: bool = True) -> GateContext:
    return GateContext(allowed=_ALL, approval=ApprovalState("auto_edit", frozenset(), cards), owner_chat=True)


def _routine_ctx() -> GateContext:
    standing = StandingState("r1", "Each morning look up news.", (), "2026-12-05")
    return GateContext(allowed=_ALL, approval=ApprovalState("auto_edit", frozenset(), True, standing=standing))


# --- hidden_in --------------------------------------------------------------------------------------------------


def test_hidden_in_matches_folded_on_word_edges_in_every_string_argument():
    values = (MARIA, "Ana", "Calle Mayor 12")
    assert hidden_in({"query": "maria lopez lawyer"}, values) == (MARIA,)
    assert hidden_in({"query": "MARÍA LÓPEZ's lawyer"}, values) == (MARIA,)
    assert hidden_in({"query": "anatomy of a lawyer"}, values) == ()             # never inside a word
    assert hidden_in({"query": "Ana", "site": "calle mayor 12 madrid"}, values) == ("Ana", "Calle Mayor 12")
    assert hidden_in({"page": 2, "query": "news", "nested": {"q": ["about ana"]}}, values) == ("Ana",)
    assert hidden_in({"query": "anything"}, ()) == ()


def test_hidden_in_reads_a_url_path_and_query_too():
    values = (MARIA,)
    assert hidden_in({"url": "https://x.com/search?q=Mar%C3%ADa+L%C3%B3pez"}, values) == (MARIA,)
    assert hidden_in({"url": "https://x.com/people/maria-lopez"}, values) == (MARIA,)
    assert hidden_in({"url": "https://x.com/people/maria_lopez/"}, values) == (MARIA,)
    assert hidden_in({"url": "https://marialopez.com/"}, values) == ()


def test_exit_tools_and_the_card_titles():
    assert EXIT_TOOLS == frozenset({"web_search", "fetch_text", "open_page"})
    search = exit_step("web_search", {"query": "María López lawyer"}, (MARIA,))
    assert search is not None and search.title == "Search the web for María López?"
    assert search.tool == "web_search" and search.arguments == {"query": "María López lawyer"}
    assert any(row.value == "María López lawyer" for row in search.rows)
    fetch = exit_step("fetch_text", {"url": "https://x.com/maria-lopez"}, (MARIA,))
    assert fetch is not None and fetch.title == "Open a page about María López?"
    opened = exit_step("open_page", {"url": "https://x.com/maria-lopez"}, (MARIA,))
    assert opened is not None and opened.title == "Open a page about María López?"
    assert opened.arguments == {"url": "https://x.com/maria-lopez"}


async def test_the_hidden_source_reads_the_chat_map_and_every_listed_name():
    sources = FakeSources()
    read = hidden_source(sources, "u1", "t1")
    assert read is not None and sources.reads == 0                          # lazy: nothing read until asked
    # one entry per listed name with its spellings; the map's old found name is not private any more, and its
    # address was not found in your own text (no "own" mark), so it is not private to a search (final review fix 1)
    assert await read() == ((MARIA, "Mari López"), ("Jon Arana",))
    assert hidden_source(None, "u1", "t1") is None
    assert hidden_source(sources, "u1", None) is None


async def test_a_failing_hidden_source_reads_nothing_and_logs_no_values(caplog):
    read = hidden_source(FakeSources(fail=True), "u1", "t1")
    assert read is not None and await read() == ()
    assert "SECRET" not in caplog.text and "Could not read" in caplog.text


# --- the gate -----------------------------------------------------------------------------------------------


async def test_own_chat_where_you_typed_the_name_runs(cfg):
    user_id = await _user(cfg)
    verdict = await Gate(cfg).decide(user_id, "b1", "web_search", {"query": "María López lawyer"}, _owner_ctx(),
                                     owner=_words("Find a lawyer for maria lopez please"), hidden=_values(MARIA))
    assert (verdict.decision, verdict.reason) == ("do", "allowed")


async def test_own_chat_where_the_name_came_from_elsewhere_asks_and_audits_hidden_exit(cfg):
    user_id = await _user(cfg)
    gate = Gate(cfg)
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "María López lawyer"}, _owner_ctx(),
                                owner=_words("Read the file and look up the person in it"), hidden=_values(MARIA))
    assert (verdict.decision, verdict.reason) == ("ask", "hidden_exit")
    opened = await gate.decide(user_id, "b1", "open_page", {"url": "https://x.com/maria-lopez"}, _owner_ctx(),
                               owner=None, hidden=_values(MARIA))
    assert (opened.decision, opened.reason) == ("ask", "hidden_exit")
    assert _audit(cfg) == [("web_search", "ask", "hidden_exit"), ("open_page", "ask", "hidden_exit")]


async def test_own_chat_with_no_card_to_show_is_needs_your_ok(cfg):
    user_id = await _user(cfg)
    verdict = await Gate(cfg).decide(user_id, "b1", "fetch_text", {"url": "https://x.com/?q=maria+lopez"},
                                     _owner_ctx(cards=False), owner=_words("hi"), hidden=_values(MARIA))
    assert (verdict.decision, verdict.reason, verdict.text) == ("never", "needs_your_ok", NEEDS_YOUR_OK_TEXT)


async def test_every_carried_value_must_be_in_your_words(cfg):
    user_id = await _user(cfg)
    verdict = await Gate(cfg).decide(user_id, "b1", "web_search", {"query": "María López and Jon Arana"},
                                     _owner_ctx(), owner=_words("look up María López"),
                                     hidden=_values(MARIA, "Jon Arana"))
    assert (verdict.decision, verdict.reason) == ("ask", "hidden_exit")


async def test_a_routine_run_goes_to_the_reviewer(cfg):
    user_id = await _user(cfg)
    worker = Saying("fits")
    gate = Gate(cfg, routine_review=RoutineReviewGuard(worker))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "María López"}, _routine_ctx(),
                                hidden=_values(MARIA), routine=None)
    assert (verdict.decision, verdict.reason) == ("never", "routine_skipped")   # no page: skipped, never run
    assert _audit(cfg) == [("web_search", "never", "routine_skipped")]


async def test_a_routine_run_whose_reviewer_says_fits_runs_audited_routine_review(cfg, monkeypatch):
    from roost.approvals.models import PendingCall
    from roost.routine_review.guard import RoutinePage
    user_id = await _user(cfg)
    step = exit_step("web_search", {"query": "María López"}, (MARIA,))
    assert isinstance(step, PendingCall)

    async def page() -> RoutinePage:
        return RoutinePage("Each morning look up news about María López.", (), (), step)
    gate = Gate(cfg, routine_review=RoutineReviewGuard(Saying("fits")))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "María López"}, _routine_ctx(),
                                hidden=_values(MARIA), routine=page)
    assert (verdict.decision, verdict.reason) == ("do", "routine_review")
    assert _audit(cfg) == [("web_search", "do", "routine_review")]


async def test_a_room_with_no_consent_never_sends_it(cfg):
    user_id = await _user(cfg)
    room = GateContext(allowed=_ALL, approval=ApprovalState("auto_edit", frozenset(), False), chain=True)
    gate = Gate(cfg, routine_review=RoutineReviewGuard(Saying("fits")))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "María López"}, room, hidden=_values(MARIA))
    assert verdict.decision == "never"


async def test_any_other_run_never_sends_it(cfg, monkeypatch):
    user_id = await _user(cfg)
    gate = Gate(cfg)
    helper = GateContext(allowed=_ALL)
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "María López"}, helper, hidden=_values(MARIA))
    assert (verdict.decision, verdict.reason, verdict.text) == ("never", "hidden_exit", HIDDEN_EXIT_TEXT)
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "off")
    off = await gate.decide(user_id, "b1", "web_search", {"query": "María López"}, _routine_ctx(),
                            hidden=_values(MARIA))
    assert (off.decision, off.reason, off.text) == ("never", "hidden_exit", HIDDEN_EXIT_TEXT)


async def test_a_public_name_or_no_hidden_source_changes_nothing(cfg):
    user_id = await _user(cfg)
    gate = Gate(cfg)
    helper = GateContext(allowed=_ALL)
    public = await gate.decide(user_id, "b1", "web_search", {"query": "Pedro Sánchez news"}, helper,
                               hidden=_values(MARIA))
    assert (public.decision, public.reason) == ("do", "allowed")
    unchecked = await gate.decide(user_id, "b1", "web_search", {"query": "María López"}, helper)
    assert (unchecked.decision, unchecked.reason) == ("do", "allowed")
    other_tool = await gate.decide(user_id, "b1", "list_tasks", {"query": "María López"}, helper,
                                   hidden=_values(MARIA))
    assert other_tool.decision == "do"


async def test_a_verdict_that_is_not_do_is_left_alone(cfg):
    user_id = await _user(cfg)
    called: list[bool] = []

    async def hidden() -> tuple[str, ...]:
        called.append(True)
        return (MARIA,)
    ctx = GateContext(allowed=frozenset({"list_tasks"}))
    verdict = await Gate(cfg).decide(user_id, "b1", "web_search", {"query": "María López"}, ctx, hidden=hidden)
    assert (verdict.decision, verdict.reason) == ("never", "not_allowed") and called == []


# --- the tool runner ----------------------------------------------------------------------------------------


@pytest.fixture
def installed_sources():
    fake = FakeSources()
    privacy_sources.install(fake)
    yield fake
    privacy_sources.install(None)


def _owner_runner(cfg, user_id: str, bot_id: str, words: tuple[str, ...]) -> ToolRunner:
    events = EventHub(cfg)
    return ToolRunner(
        user_id=user_id, bot_id=bot_id, desk=DeskFactory(cfg).for_bot(bot_id), gate=Gate(cfg),
        activity=ActivityBoard(), events=events, allowed=_ALL, domain=build_domain_tools(cfg, events),
        approval=ApprovalState("auto_edit", frozenset(), True), cards=True, thread_id="t1", user_started=True,
        owner=_words(*words),
        run_steps=RunSteps(events, user_id=user_id, bot_id=bot_id, thread_id="t1", run_id="run-1"),
    )


async def test_the_runner_parks_a_search_with_a_name_you_never_typed_on_its_card(cfg, installed_sources):
    user_id = await _user(cfg)
    bot = await make_bot(cfg, user_id, "Scout")
    runner = _owner_runner(cfg, user_id, bot.id, ("Look up the person in my notes",))
    text = await runner.run(ToolCallRequested(id="c1", name="web_search", arguments={"query": "Jon Arana lawyer"}))
    assert text == PARKED_TEXT
    assert runner.parked is not None and runner.parked.title == "Search the web for Jon Arana?"
    assert runner.parked.tool == "web_search" and runner.parked.arguments == {"query": "Jon Arana lawyer"}


async def test_the_runner_opens_a_page_about_a_name_on_an_open_card_you_can_say_yes_to(cfg, installed_sources):
    from roost.talk.new_site import open_card_host
    user_id = await _user(cfg)
    bot = await make_bot(cfg, user_id, "Scout")
    runner = _owner_runner(cfg, user_id, bot.id, ("hi",))
    text = await runner.run(ToolCallRequested(id="c1", name="open_page",
                                              arguments={"url": "https://example.com/mari-lopez"}))
    assert text == PARKED_TEXT and runner.parked is not None
    assert runner.parked.title == "Open a page about María López?"   # the entry's listed spelling (final fix 3)
    assert open_card_host(runner.parked) == "example.com"                     # Yes opens exactly that address


async def test_the_runner_lets_a_search_run_past_the_gate_when_you_named_it(cfg, installed_sources, monkeypatch):
    user_id = await _user(cfg)
    bot = await make_bot(cfg, user_id, "Scout")
    runner = _owner_runner(cfg, user_id, bot.id, ("Find Jon Arana's lawyer",))
    ran: list[dict[str, Any]] = []

    async def fake_search(arguments: dict[str, Any]) -> str:
        ran.append(arguments)
        return "results"
    monkeypatch.setattr(runner, "_web_search", fake_search)
    text = await runner.run(ToolCallRequested(id="c1", name="web_search", arguments={"query": "Jon Arana lawyer"}))
    assert text == "results" and ran == [{"query": "Jon Arana lawyer"}] and runner.parked is None


async def test_a_routine_search_with_an_unnamed_private_name_is_refused_and_keeps_no_skip(cfg, installed_sources):
    from roost.routine_review.guard import ROUTINE_HIDDEN_EXIT_TEXT
    from roost.routine_review.reads import RoutineConsent
    from roost.routine_review.run import RoutineReviewKit
    from roost.routine_review.store import RoutineReviewStore

    class Reads:
        async def page(self, user_id: str, routine_id: str) -> RoutineConsent | None:
            return RoutineConsent("Each morning look up the news.", (), ())
    from roost.routines.models import RoutineDraft
    from roost.routines.schedule import parse_schedule
    from roost.routines.store import RoutineStore
    from roost.talk.store import TalkStore
    user_id = await _user(cfg)
    bot = await make_bot(cfg, user_id, "Scout")
    routine = await RoutineStore(cfg, TalkStore(cfg)).create(user_id, RoutineDraft(
        bot_id=bot.id, name="News", instructions="Each morning look up the news.",
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    standing = StandingState(routine.id, "Each morning look up the news.", (), "2026-12-05")
    events, store = EventHub(cfg), RoutineReviewStore(cfg)
    runner = ToolRunner(
        user_id=user_id, bot_id=bot.id, desk=DeskFactory(cfg).for_bot(bot.id),
        gate=Gate(cfg, routine_review=RoutineReviewGuard(Saying("ask"))), activity=ActivityBoard(), events=events,
        allowed=_ALL, domain=build_domain_tools(cfg, events), thread_id=routine.thread_id,
        approval=ApprovalState("auto_edit", frozenset(), True, standing=standing),
        run_id="run-1", from_routine=True, routine_review=RoutineReviewKit(Reads(), store),
    )
    text = await runner.run(ToolCallRequested(id="c1", name="web_search", arguments={"query": "María López"}))
    assert text == ROUTINE_HIDDEN_EXIT_TEXT
    assert await store.skips_for_run(user_id, "run-1") == ()
