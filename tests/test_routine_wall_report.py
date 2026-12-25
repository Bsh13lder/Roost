"""A routine run that met a wall and then got past it on the same site is not Stuck, and a failure Report never
shows the "On it" lines or the quiet sentinel (owner, 2026-11-16: Gigs' "Stuck" Report that ended "[nothing
new]")."""

from __future__ import annotations

import json

import roost.talk.tool_runner as tool_runner_module
from roost.bots.models import BotStatus
from roost.desk import PageText
from roost.desk.stuck import Block
from roost.llm.types import ToolCallRequested
from roost.routines.reports import failure_partial
from roost.talk.turn import TurnResult
from test_fetch_text import ARTICLE_HTML
from test_routine_reports import Rigged as ReportRig, _run_with, say
from test_routine_trust import (  # noqa: F401 (fixtures)
    CHALLENGE, NEWS, NEWS_PAGE, SHOP, Rigged, _say, _tool, bot, cfg, clock, user_id,
)

SHOP_PAGE = PageText(url=SHOP, title="Shop", text="Two jobs.", truncated=False, status=200)
WALL = Block(reason="challenge", url=SHOP, host="shop.example", note="")
REPLY = "On it: checking.\n\n[nothing new]"


def _open(call_id: str, url: str):
    if url == "read":
        return _tool(ToolCallRequested(id=call_id, name="read_page", arguments={}))
    if url == "fetch":
        return _tool(ToolCallRequested(id=call_id, name="fetch_text", arguments={"url": SHOP}))
    return _tool(ToolCallRequested(id=call_id, name="open_page", arguments={"url": url}))


async def _routine_run(cfg, clock, user_id, bot, monkeypatch, opens: tuple[str, ...], shop: tuple[PageText, ...]):  # noqa: F811
    monkeypatch.setattr(tool_runner_module, "STUCK_CHALLENGE_WAIT_SECONDS", 0.01)
    steps = [_open(f"o{n}", url) for n, url in enumerate(opens)]
    rig = Rigged(cfg, clock, {"Scout": [*steps, _say(REPLY)]})
    rig.desks.for_bot(bot.id).serve(SHOP, *shop)
    rig.desks.for_bot(bot.id).serve(NEWS, NEWS_PAGE)
    rig.desks.for_bot(bot.id).serve_file(SHOP, ARTICLE_HTML)
    routine = await rig.routine(user_id, bot, instructions=f"Check {NEWS} and {SHOP}.")
    await rig.fire()
    [run] = await rig.runs.list_for_routine(user_id, routine.id)
    return rig, run


async def test_a_wall_then_a_clean_page_on_the_same_site_is_a_done_run(cfg, clock, user_id, bot, monkeypatch):  # noqa: F811
    # a challenge gets two reads per open (rung 1's repeat), so the second open of the shop gets in
    rig, run = await _routine_run(cfg, clock, user_id, bot, monkeypatch, (SHOP, SHOP),
                                  (CHALLENGE, CHALLENGE, SHOP_PAGE))

    assert run.state == "done"
    assert await rig.reports(user_id, bot.id) == []
    stored = await rig.bots.get(user_id, bot.id)
    assert stored is not None and stored.status is not BotStatus.STUCK


async def test_a_wall_after_a_clean_page_of_the_same_site_is_a_done_run(cfg, clock, user_id, bot, monkeypatch):  # noqa: F811
    # Gigs, 2026-11-18: the job search was read, then a second open of it met the check
    rig, run = await _routine_run(cfg, clock, user_id, bot, monkeypatch, (SHOP, "read"), (SHOP_PAGE, CHALLENGE))

    assert run.state == "done"
    stored = await rig.bots.get(user_id, bot.id)
    assert stored is not None and stored.status is not BotStatus.STUCK


async def test_a_fetched_page_of_the_walled_site_gets_past_the_wall(cfg, clock, user_id, bot, monkeypatch):  # noqa: F811
    rig, run = await _routine_run(cfg, clock, user_id, bot, monkeypatch, (SHOP, "fetch"), (CHALLENGE,))

    assert run.state == "done"
    assert await rig.reports(user_id, bot.id) == []


async def test_a_page_that_stays_blocked_keeps_the_wall(cfg, clock, user_id, bot, monkeypatch):  # noqa: F811
    rig, run = await _routine_run(cfg, clock, user_id, bot, monkeypatch, (SHOP, "read"), (CHALLENGE,))

    assert run.state == "error"
    [report] = await rig.reports(user_id, bot.id)
    assert report.headline == "Stuck: Morning news on shop.example"
    assert "On it" not in report.text and "nothing new" not in report.text


async def test_a_failure_report_quotes_only_the_bots_own_news(cfg, clock, user_id, bot):  # noqa: F811
    rig = ReportRig(cfg, {"Scout": [say("x")]}, clock)
    routine = await rig.routine(user_id, bot)
    reply = "On it: checking the shop.\n\nThe job page wants a check.\n\n[nothing new]"

    await _run_with(rig, user_id, bot, routine, TurnResult(reply, True, False, wall=WALL), "done")

    reports = [json.loads(m.body) for m in await rig.main_messages(user_id, bot) if m.kind == "report"]
    assert reports[0]["headline"] == "Stuck: Morning news on shop.example"
    assert "The job page wants a check." in reports[0]["text"]
    assert "On it" not in reports[0]["text"] and "nothing new" not in reports[0]["text"]


def test_the_failure_partial_drops_on_it_lines_and_the_sentinel():
    assert failure_partial("On it: checking.\n\n[nothing new]") == ""
    assert failure_partial("On it: checking.\n\nHalf done: 3 of 5.\n**[nothing new]**") == "Half done: 3 of 5."
    assert failure_partial("  ") == ""
    assert failure_partial("I found 2 jobs.") == "I found 2 jobs."
