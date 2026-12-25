"""Better web search (owner, 2026-11-11, research A): an engine chain through ddgs in the gateway process, a fall
back to the browser path, page / site / time arguments, dedupe, a per-user cache, and the research prompt."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from roost.bots.models import Avatar, Bot, BotStatus
from roost.config import load_config
from roost.constants import (
    WEB_SEARCH_BACKENDS, WEB_SEARCH_CACHE_MAX, WEB_SEARCH_CACHE_TTL_S, WEB_SEARCH_MAX_RESULTS, WEB_SEARCH_PAGE_MAX,
    WEB_SEARCH_TIMES, WEB_SEARCH_URL,
)
from roost.db.connection import init_db
from roost.gateway.auth import register_user
from roost.llm.types import ToolCallRequested, TurnDone
from roost.research import engines as engines_module
from roost.research.cache import SearchCache
from roost.research.engines import chain_search, map_results
from roost.research.results import SearchResult
from roost.research.search import (
    BAD_PAGE_TEXT, BAD_SITE_TEXT, BAD_TIME_TEXT, NO_MORE_PAGES_TEXT, SearchArgs, dedupe_results, engine_query,
    fallback_url, search_args, wrap_results,
)
from roost.research.searcher import WebSearcher, default_searcher
from roost.research.tool_specs import WEB_SEARCH_SPEC
from roost.talk import tool_runner as tool_runner_module
from roost.talk.chat_feel import RESEARCH_RULE, SOURCE_RULE
from roost.talk.instructions import build_instructions
from team_helpers import make_bot, make_rig, say, send, team_model, wait_idle

PASSWORD = "pw-123456"


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _raw(n: int, host: str = "a.example") -> dict[str, str]:
    return {"title": f"Title {n}", "href": f"https://{host}/p{n}", "body": f"Body {n}"}


# --- the arguments ----------------------------------------------------------------------------------------------

def test_the_arguments_are_read_and_the_bad_ones_refused():
    args = search_args({"query": " best  kettles ", "page": 2, "site": "Shop.Example", "time": "week"})
    assert args == SearchArgs(query="best kettles", page=2, site="shop.example", time="week")
    assert search_args({"query": "kettles"}) == SearchArgs(query="kettles")
    assert search_args({"query": "kettles", "page": "3"}) == SearchArgs(query="kettles", page=3)
    assert search_args({"query": "kettles", "site": "https://www.shop.example/x?y=1"}).site == "shop.example"
    assert search_args({"query": "kettles", "page": 0}) == BAD_PAGE_TEXT
    assert search_args({"query": "kettles", "page": WEB_SEARCH_PAGE_MAX + 1}) == BAD_PAGE_TEXT
    assert search_args({"query": "kettles", "page": "two"}) == BAD_PAGE_TEXT
    assert search_args({"query": "kettles", "site": "not a host"}) == BAD_SITE_TEXT
    assert search_args({"query": "kettles", "site": "localhost"}) == BAD_SITE_TEXT
    assert search_args({"query": "kettles", "site": "a.example:8080"}) == BAD_SITE_TEXT
    assert search_args({"query": "kettles", "time": "decade"}) == BAD_TIME_TEXT
    assert set(WEB_SEARCH_TIMES) == {"day", "week", "month", "year"}


def test_the_engine_query_and_the_fallback_address_carry_the_site_and_the_time():
    args = SearchArgs(query="kettles", site="shop.example", time="month")
    assert engine_query(args) == "site:shop.example kettles"
    assert engine_query(SearchArgs(query="kettles")) == "kettles"
    url = fallback_url(args)
    assert url.startswith(WEB_SEARCH_URL) and "q=site%3Ashop.example+kettles" in url and "df=m" in url
    assert "df=" not in fallback_url(SearchArgs(query="kettles"))


def test_the_spec_offers_page_site_and_time():
    props = WEB_SEARCH_SPEC.input_schema["properties"]
    assert set(props) == {"query", "page", "site", "time"}
    assert props["time"]["enum"] == list(WEB_SEARCH_TIMES) and props["page"]["maximum"] == WEB_SEARCH_PAGE_MAX
    assert WEB_SEARCH_SPEC.input_schema["required"] == ["query"]


# --- the results ------------------------------------------------------------------------------------------------

def test_results_are_mapped_and_odd_links_left_out():
    raw = [_raw(1), {"title": "x", "href": "javascript:alert(1)", "body": ""},
           {"title": "ad", "href": "https://duckduckgo.com/y.js?ad=1", "body": ""},
           {"title": "no href", "body": "b"}, {"title": 3, "href": "https://b.example/", "body": None}]
    results = map_results(raw)
    assert results == (SearchResult("Title 1", "https://a.example/p1", "Body 1"), SearchResult("", "https://b.example/"))


def test_results_are_deduped_by_address_and_capped():
    many = [SearchResult(f"t{n}", f"https://a.example/p{n % 3}#frag{n}") for n in range(20)]
    deduped = dedupe_results(many)
    assert [r.url for r in deduped] == [f"https://a.example/p{n}#frag{n}" for n in range(3)]
    assert len(dedupe_results(SearchResult("t", f"https://a.example/{n}") for n in range(40))) == WEB_SEARCH_MAX_RESULTS


def test_the_wrapper_names_the_page():
    assert "(page 2)" in wrap_results("kettles", (SearchResult("t", "https://a.example/"),), page=2)
    assert "(page" not in wrap_results("kettles", (SearchResult("t", "https://a.example/"),))


# --- the chain --------------------------------------------------------------------------------------------------

async def test_the_chain_tries_the_backends_in_order_and_the_first_with_results_wins():
    calls: list[str] = []

    def fake(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
        calls.append(backend)
        if backend == "one":
            raise RuntimeError("rate limited")
        if backend == "two":
            return []
        return [_raw(1, host=backend + ".example")]

    results = await chain_search(SearchArgs(query="k"), call=fake, backends=("one", "two", "three", "four"))
    assert calls == ["one", "two", "three"]
    assert results == (SearchResult("Title 1", "https://three.example/p1", "Body 1"),)


async def test_a_slow_backend_times_out_and_the_next_one_answers():
    def fake(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
        if backend == "slow":
            time.sleep(0.3)
        return [_raw(2, host=backend + ".example")]

    results = await chain_search(SearchArgs(query="k"), call=fake, backends=("slow", "quick"), timeout=0.05)
    assert results[0].url == "https://quick.example/p2"


async def test_the_chain_stops_when_its_budget_is_spent_and_gives_nothing_when_every_backend_fails():
    calls: list[str] = []
    now = [0.0]

    def clock() -> float:
        return now[0]

    def fake(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
        calls.append(backend)
        now[0] += 100.0
        raise RuntimeError("down")

    assert await chain_search(SearchArgs(query="k"), call=fake, backends=("a", "b", "c"), clock=clock) == ()
    assert calls == ["a"]


def test_the_backend_order_is_fixed_and_known_to_ddgs():
    """The constant names only engines the installed ddgs offers for text, in our order (Google and Bing are
    disabled upstream in ddgs 9.16; Yahoo leads, the one that answered live on 2026-11-11)."""
    from ddgs.engines import ENGINES

    assert WEB_SEARCH_BACKENDS[0] == "yahoo" and "duckduckgo" in WEB_SEARCH_BACKENDS
    assert all(name in ENGINES["text"] for name in WEB_SEARCH_BACKENDS)
    assert engines_module.available_backends() == WEB_SEARCH_BACKENDS


# --- the cache --------------------------------------------------------------------------------------------------

def test_the_cache_hits_misses_expires_and_is_per_user():
    now = [1000.0]
    cache = SearchCache(clock=lambda: now[0])
    args = SearchArgs(query="kettles", page=1)
    found = (SearchResult("t", "https://a.example/"),)
    assert cache.get("u1", args) is None
    cache.put("u1", args, found)
    assert cache.get("u1", args) == found
    assert cache.get("u2", args) is None
    assert cache.get("u1", SearchArgs(query="kettles", page=2)) is None
    now[0] += WEB_SEARCH_CACHE_TTL_S - 1
    assert cache.get("u1", args) == found
    now[0] += 2
    assert cache.get("u1", args) is None


def test_the_cache_keeps_at_most_its_cap_and_drops_the_oldest():
    cache = SearchCache(clock=lambda: 0.0)
    found = (SearchResult("t", "https://a.example/"),)
    for n in range(WEB_SEARCH_CACHE_MAX + 1):
        cache.put("u1", SearchArgs(query=f"q{n}"), found)
    assert cache.get("u1", SearchArgs(query="q0")) is None
    assert cache.get("u1", SearchArgs(query=f"q{WEB_SEARCH_CACHE_MAX}")) == found
    assert len(cache) == WEB_SEARCH_CACHE_MAX


def test_the_default_searcher_has_no_engines_on_a_fake_desk():
    """Tests and the scripted E2E never reach the web: a fake desk keeps the browser path alone."""
    searcher = default_searcher()
    assert searcher.engines is None and searcher is default_searcher()


# --- the tool in a run -------------------------------------------------------------------------------------------

def _call(call_id: str, name: str, **arguments) -> ToolCallRequested:
    return ToolCallRequested(id=call_id, name=name, arguments=arguments)


def _results_of(model) -> list[str]:
    seen = [turn.text for request in model.requests for turn in request.turns if turn.role == "tool"]
    return list(dict.fromkeys(seen))


def _searcher_with(fake, monkeypatch) -> WebSearcher:
    async def engines(args: SearchArgs):
        return await chain_search(args, call=fake, backends=("one", "two"))

    searcher = WebSearcher(engines=engines, cache=SearchCache())
    monkeypatch.setattr(tool_runner_module, "default_searcher", lambda: searcher)
    return searcher


async def _run(cfg, steps):
    user = (await register_user(cfg, "alice", PASSWORD)).id
    bot = await make_bot(cfg, user, "Helper")
    model = team_model({"Helper": steps})
    rig = make_rig(cfg, model)
    desk = rig.desks.for_bot(bot.id, bot.computer)
    thread = await rig.talk.create_thread(user, bot.id)
    await send(rig, user, bot.id, thread.id, "Find me a good kettle.")
    await wait_idle(rig.runner, timeout=8)
    return desk, model, await rig.talk.list_messages(user, thread.id)


async def test_an_engine_search_never_touches_the_browser_and_still_taints_and_opens_its_hosts(cfg, monkeypatch):
    calls: list[tuple[str, SearchArgs]] = []

    def fake(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
        calls.append((backend, args))
        return [_raw(1, host="kettles.example"), _raw(1, host="kettles.example"), _raw(2, host="tea.example")]

    _searcher_with(fake, monkeypatch)
    desk, model, messages = await _run(cfg, [
        [_call("s", "web_search", query="best kettle", site="kettles.example", time="year"), TurnDone("tool_use")],
        [_call("t", "web_search", query="best kettle", site="kettles.example", time="year"), TurnDone("tool_use")],
        [_call("o", "open_page", url="https://tea.example/green"), TurnDone("tool_use")],
        [_call("e", "open_page", url="https://evil.example/"), TurnDone("tool_use")],
        say("Done.")])
    assert not any(url.startswith(WEB_SEARCH_URL) for url in desk.open_page_calls)
    assert "https://tea.example/green" in desk.open_page_calls and "https://evil.example/" not in desk.open_page_calls
    assert calls == [("one", SearchArgs(query="best kettle", site="kettles.example", time="year"))]   # cached once
    texts = _results_of(model)
    assert any("1. Title 1" in t and "2. Title 2" in t and "3." not in t for t in texts)   # deduped
    assert [m for m in messages if m.role == "bot" and m.kind == "text"][-1].tainted


async def test_when_every_engine_fails_the_browser_path_answers_as_before(cfg, monkeypatch):
    def fake(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
        raise RuntimeError("down")

    _searcher_with(fake, monkeypatch)
    desk, model, _ = await _run(cfg, [
        [_call("s", "web_search", query="kettles"), TurnDone("tool_use")],
        [_call("p", "web_search", query="kettles", page=2), TurnDone("tool_use")],
        say("Done.")])
    assert desk.open_page_calls and desk.open_page_calls[0].startswith(WEB_SEARCH_URL)
    texts = _results_of(model)
    assert any("The best kettles of 2026" in t for t in texts)
    assert any(NO_MORE_PAGES_TEXT in t for t in texts) and len(desk.open_page_calls) == 1


async def test_the_chain_runs_off_the_event_loop():
    """ddgs is synchronous: the chain runs it in a thread, so the loop keeps serving while an engine answers."""
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    def fake(backend: str, args: SearchArgs) -> list[dict[str, Any]]:
        time.sleep(0.1)
        return [_raw(1)]

    task = asyncio.create_task(ticker())
    try:
        await chain_search(SearchArgs(query="k"), call=fake, backends=("one",))
    finally:
        task.cancel()
    assert ticks >= 3


# --- the prompt ---------------------------------------------------------------------------------------------------

_BOT = Bot(
    id="bot-1", user_id="user-1", name="Scout", job="read the news", instructions="",
    avatar=Avatar("round", "#22c55e", "none"), template_id=None, status=BotStatus.RESTING, model_override=None,
    created_at="2026-10-13T00:00:00+00:00", updated_at="2026-10-13T00:00:00+00:00",
)


def test_the_research_rule_and_the_sources_list_reach_every_run():
    prompt = build_instructions(_BOT, origins=("your message",))
    assert RESEARCH_RULE in prompt and SOURCE_RULE in prompt
    assert "2 or 3" in RESEARCH_RULE and "cross-check" in RESEARCH_RULE.lower()
    assert "Sources" in SOURCE_RULE and "two or more" in SOURCE_RULE
    assert len(RESEARCH_RULE) < 600
