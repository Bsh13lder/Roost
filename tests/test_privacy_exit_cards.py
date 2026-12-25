"""Private names, task 7 (fix round 1): Allow on a private-name card, or Do it on such a kept skip, runs the stored
call exactly, like every other Ask card.

A web search or page that carries a private name parks on a card ("Search the web for Jon Arana?"). Allow runs that
search or page read through the bot's own browser (``roost/approvals/web_reads.py``), audited ``approved``, and the
run that carries on reads the results, with their addresses in its link scope. Do it on a kept page skip opens it on
the bot's computer, audited ``skip_done``; a kept search or page read runs nothing (no run would read it) and says so;
any other Open-card skip still runs nothing. Past the routine's skip caps, such a call gets the
private-name refusal, never D3's wording."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace

import pytest

from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import ApprovalState, PendingCall, steps_from_json, steps_json
from roost.approvals.service import ApprovalService
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.web_reads import WebReads
from roost.approvals.wiring import ApprovalWiring
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import db_session, get_db_path, init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.llm.types import ToolCallRequested, TurnDone
from roost.privacy import sources as privacy_sources
from roost.privacy.constants import HIDDEN_EXIT_TEXT, SKIP_WEB_READ_TEXT
from roost.privacy.exits import exit_step
from roost.research.cache import SearchCache
from roost.research.results import SearchResult
from roost.research.search import SearchArgs
from roost.research.searcher import WebSearcher
from roost.routine_review.guard import RoutinePage, RoutineReviewGuard
from roost.routine_review.models import RoutineSkip, skip_as_card
from roost.standing.models import StandingState
from roost.talk.gate import Gate, GateContext
from roost.talk.new_site import PageOpens, page_step
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.work.queue import WorkQueue
from team_helpers import RecordingModel, make_bot, say, send, wait_idle
from test_privacy_exits import FakeSources, Saying

REQUEST = "Look up the person from my notes and tell me who their lawyer is."
FOUND = SearchResult("Arana Law Firm, Bilbao", "https://arana-law.example/team", "Lawyers in Bilbao")
STORY = "https://news.example/story/jon-arana"
_PARAGRAPH = (
    "The firm grew a great deal this year, and most of the cases it took on were quieter, faster and a little "
    "more expensive than the ones from the year before. We read each filing several times and timed the results, "
    "then we looked at how easy each case was to follow, argue and close. "
)
STORY_HTML = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'><title>A Bilbao lawyer</title></head><body><main>"
    "<h1>A Bilbao lawyer</h1>" + "".join(f"<p>Paragraph {i}. {_PARAGRAPH}</p>" for i in range(1, 9))
    + "<p>More at <a href='https://more.example/firm'>the firm's page</a>.</p></main></body></html>"
).encode("utf-8")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def user_id(cfg):
    return (await register_user(cfg, "alice", "pw-123456")).id


@pytest.fixture(autouse=True)
def installed_sources():
    privacy_sources.install(FakeSources())
    yield
    privacy_sources.install(None)


class Engines:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def __call__(self, args: SearchArgs) -> tuple[SearchResult, ...]:
        self.asked.append(args.query)
        return (FOUND,)


@dataclass(frozen=True)
class _Rig:
    runner: TurnRunner
    model: RecordingModel
    talk: TalkStore
    desks: DeskFactory
    cards: ApprovalStore
    answers: ApprovalService
    executor: ApprovedCalls
    engines: Engines


def _rig(cfg, script) -> _Rig:
    bots, talk, events, desks = BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg)
    cards, sessions = ApprovalStore(cfg), SessionOks()
    model = RecordingModel(ScriptedTeamModel({"Gela": script}))
    runner = TurnRunner(cfg, bots, talk, events, desks, model, ActivityBoard(),
                        approvals=ApprovalWiring(cards, sessions, None, None))
    engines = Engines()
    web = WebReads(bots, desks, searcher=WebSearcher(engines=engines, cache=SearchCache()))
    executor = ApprovedCalls(runner.domain, Gate(cfg), talk, events, pages=PageOpens(bots, desks), web=web)
    answers = ApprovalService(cards, talk, events, runner, executor, sessions)
    return _Rig(runner, model, talk, desks, cards, answers, executor, engines)


def _call(call_id: str, name: str, **arguments):
    return [ToolCallRequested(id=call_id, name=name, arguments=arguments), TurnDone("tool_use")]


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


async def _allow(cfg, user_id: str, script: list, title: str, *, serve: bool = False) -> tuple[_Rig, str, str]:
    """Your message parks the bot's first call on a private-name card; you press Allow."""
    bot = await make_bot(cfg, user_id, "Gela")
    rig = _rig(cfg, script)
    if serve:
        rig.desks.for_bot(bot.id).serve_file(STORY, STORY_HTML)
    thread = await rig.talk.create_thread(user_id, bot.id)
    await send(rig, user_id, bot.id, thread.id, REQUEST)    # type: ignore[arg-type]
    await wait_idle(rig.runner, timeout=8)
    [card] = await rig.cards.list_open(user_id)
    assert card.steps[0].title == title and card.steps[0].private_exit
    await rig.answers.answer(user_id, card.id, "yes")
    await wait_idle(rig.runner, timeout=8)
    return rig, card.id, bot.id


async def _continue_scope(cfg, user_id: str, card_id: str) -> tuple[str, ...]:
    async with db_session(cfg) as db:
        row = await (await db.execute("SELECT answer_item_id FROM approval_cards WHERE id = ?",
                                      (card_id,))).fetchone()
    item = await WorkQueue(cfg).get(user_id, row["answer_item_id"])
    assert item is not None
    return item.link_scope


async def test_allow_on_a_search_card_runs_the_search_and_the_bot_reads_the_results(cfg, user_id):
    rig, card_id, _ = await _allow(cfg, user_id, [_call("c1", "web_search", query="Jon Arana lawyer"),
                                                  say("Their lawyer is at Arana Law Firm.")],
                                   "Search the web for Jon Arana?")
    assert rig.engines.asked == ["Jon Arana lawyer"]
    assert "Arana Law Firm, Bilbao" in str(rig.model.requests[-1])           # the approval result, read by the bot
    assert ("web_search", "do", "approved") in _audit(cfg)
    assert FOUND.url in await _continue_scope(cfg, user_id, card_id)        # the results may be opened next
    assert tuple(await rig.cards.list_open(user_id)) == ()                   # no second card: no loop


async def test_allow_on_a_page_card_reads_the_page_and_the_bot_reads_its_text(cfg, user_id):
    rig, card_id, bot_id = await _allow(cfg, user_id, [_call("c1", "fetch_text", url=STORY), say("Read it.")],
                                        "Open a page about Jon Arana?", serve=True)
    assert rig.desks.for_bot(bot_id).fetch_calls == [STORY]
    assert "Paragraph 1." in str(rig.model.requests[-1])
    assert ("fetch_text", "do", "approved") in _audit(cfg)
    assert "https://more.example/firm" in await _continue_scope(cfg, user_id, card_id)


# --- Do it on a kept skip ---------------------------------------------------------------------------------------


def _skip(user_id: str, bot_id: str, step: PendingCall) -> RoutineSkip:
    stored = steps_from_json(steps_json((step,)))[0]                       # as the skip store keeps it
    return RoutineSkip(id="s1", user_id=user_id, bot_id=bot_id, routine_id=None, run_id="run-1", thread_id="t1",
                       tool=step.tool, state="open", step=stored, created_at="2026-12-05T10:00:00+00:00",
                       closed_at=None)


async def test_do_it_on_a_kept_private_name_page_skip_opens_it_on_the_bots_computer(cfg, user_id):
    bot = await make_bot(cfg, user_id, "Gela")
    rig = _rig(cfg, [])
    step = exit_step("open_page", {"url": STORY}, ("Jon Arana",))
    assert step is not None
    outcome = await rig.executor.run(user_id, skip_as_card(_skip(user_id, bot.id, step)), step, reason="skip_done")
    assert outcome.ok and STORY in rig.desks.for_bot(bot.id).open_page_calls
    assert _audit(cfg) == [("open_page", "do", "skip_done")]


async def test_do_it_on_a_kept_search_or_page_read_skip_runs_nothing_and_says_why(cfg, user_id):
    """Fix round 2: its text would reach only your screen (no run reads it), so nothing runs, the fixed sentence is
    the answer, and the skip closes as failed (nothing ran). Never web text from a skip route."""
    from roost.routine_review.service import RoutineReviewService
    from roost.routine_review.store import RoutineReviewStore
    from roost.routines.store import RoutineStore
    bot = await make_bot(cfg, user_id, "Gela")
    rig = _rig(cfg, [])
    rig.desks.for_bot(bot.id).serve_file(STORY, STORY_HTML)
    store = RoutineReviewStore(cfg)
    service = RoutineReviewService(store, rig.executor, EventHub(cfg), RoutineStore(cfg, TalkStore(cfg)))
    for name, arguments in (("web_search", {"query": "Jon Arana lawyer"}), ("fetch_text", {"url": STORY})):
        step = exit_step(name, arguments, ("Jon Arana",))
        assert step is not None
        skip = await store.add_skip(user_id, bot_id=bot.id, routine_id=None, run_id="run-1", thread_id="t1",
                                    step=step, source="handoff")
        done = await service.do(user_id, skip.id)
        assert done is not None and done.text == SKIP_WEB_READ_TEXT, name
        assert done.skip.state == "failed"
    assert rig.engines.asked == [] and rig.desks.for_bot(bot.id).fetch_calls == []
    assert _audit(cfg) == []                                                   # nothing ran, so nothing is audited
    page = exit_step("open_page", {"url": STORY}, ("Jon Arana",))
    assert page is not None
    kept = await store.add_skip(user_id, bot_id=bot.id, routine_id=None, run_id="run-1", thread_id="t1", step=page,
                                source="handoff")
    opened = await service.do(user_id, kept.id)                                # the skip route reads it back whole
    assert opened is not None and opened.skip.state == "done" and STORY in rig.desks.for_bot(bot.id).open_page_calls
    assert _audit(cfg) == [("open_page", "do", "skip_done")]


async def test_any_other_open_card_skip_or_unmarked_web_read_still_runs_nothing(cfg, user_id):
    bot = await make_bot(cfg, user_id, "Gela")
    rig = _rig(cfg, [])
    plain_open = page_step(STORY)
    plain_search = PendingCall(tool="web_search", arguments={"query": "news"}, topic=None, title="Search")
    for step in (plain_open, plain_search):
        outcome = await rig.executor.run(user_id, skip_as_card(_skip(user_id, bot.id, step)), step,
                                         reason="skip_done")
        assert not outcome.ok
    card = replace(skip_as_card(_skip(user_id, bot.id, plain_search)), from_skip=False)
    assert not (await rig.executor.run(user_id, card, plain_search)).ok        # never a search the bot made up
    assert rig.engines.asked == [] and _audit(cfg) == []


async def test_a_private_name_step_survives_storage_and_a_plan_never_runs_it(cfg, user_id):
    bot = await make_bot(cfg, user_id, "Gela")
    rig = _rig(cfg, [])
    step = exit_step("web_search", {"query": "Jon Arana"}, ("Jon Arana",))
    assert step is not None and steps_from_json(steps_json((step,)))[0].private_exit
    assert "private_exit" not in steps_json((page_step(STORY),))               # older steps keep their shape
    card = replace(skip_as_card(_skip(user_id, bot.id, step)), from_skip=False)
    assert not (await rig.executor.run(user_id, card, step, reason="plan_accepted")).ok
    bare = ApprovedCalls(rig.runner.domain, Gate(cfg), rig.talk, EventHub(cfg))
    assert not (await bare.run(user_id, card, step)).ok                         # no web reads wired: never runs


# --- past the routine's skip caps -------------------------------------------------------------------------------


async def test_past_the_skip_caps_a_private_name_search_gets_the_private_name_refusal(cfg, user_id):
    step = exit_step("web_search", {"query": "Jon Arana"}, ("Jon Arana",))
    assert step is not None

    async def page() -> RoutinePage:
        return RoutinePage("Each morning look up news.", (), (), step, skips_today=10_000)
    standing = StandingState("r1", "Each morning look up news.", (), "2026-12-05")
    ctx = GateContext(allowed=frozenset(CATALOG),
                      approval=ApprovalState("auto_edit", frozenset(), True, standing=standing))

    async def hidden() -> tuple[str, ...]:
        return ("Jon Arana",)
    gate = Gate(cfg, routine_review=RoutineReviewGuard(Saying("fits")))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "Jon Arana"}, ctx, hidden=hidden,
                                routine=page)
    assert (verdict.decision, verdict.reason, verdict.text) == ("never", "hidden_exit", HIDDEN_EXIT_TEXT)
    assert _audit(cfg) == [("web_search", "never", "hidden_exit")]
