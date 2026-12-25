"""A routine run's skipped changes in its Report (smart reviewer, Task 6): "Skipped (needs your OK):" and one line
per skip under the bot's reply, the skips' ids in ``ReportBody.skip_ids`` for the web's chips, and a quiet
"nothing new" run that skipped something still posts a Report."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from roost.approvals.models import BotApproval
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.constants import REPORT_TEXT_MAX_CHARS, REPORTS_PER_BOT_PER_HOUR
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.llm.types import TextDelta, ToolCallRequested, TurnDone
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.store import RoutineReviewStore
from roost.routines.hooks import RoutineHooks
from roost.routines.launcher import RoutineLauncher
from roost.routines.models import ReportBody, RoutineDraft
from roost.routines.reports import with_skips
from roost.routines.runs import RoutineRunStore
from roost.routines.schedule import parse_schedule
from roost.routines.scheduler import RoutineScheduler
from roost.routines.store import RoutineStore
from roost.routines.texts import SKIPPED_HEADING, skipped_lines
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from team_helpers import make_bot, wait_idle

NOW = datetime(2026, 10, 21, 8, 0, tzinfo=timezone.utc)
SCHEDULE = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["10:07"]})
INSTRUCTIONS = "Each morning tidy my tasks: delete the ones that are done."


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def _rig(cfg):
    user_id = (await register_user(cfg, "alice", "pw-123456")).id
    bot = await make_bot(cfg, user_id, "Tidy")
    await BotStore(cfg).set_approval(user_id, bot.id, BotApproval("auto_edit", frozenset()), auto_review=False)
    domain = build_domain_tools(cfg, EventHub(cfg))
    clean = RecordContext(user_id=user_id, bot_id=bot.id, tainted=False)
    await domain.run("add_note", {"title": "Packing list", "content": "Socks"}, clean)
    return user_id, bot.id


DELETE_NOTE = ToolCallRequested(id="d1", name="delete_note", arguments={"note": "Packing list"})


def _skipping(reply: str) -> list[list]:
    """The bot tries to delete a note (beyond its instructions: skipped), then replies ``reply``."""
    return [[DELETE_NOTE, TurnDone("tool_use")], [TextDelta(reply), TurnDone("end_turn")]]


async def _fire(cfg, user_id: str, bot_id: str, script: list[list]) -> tuple[list[ReportBody], RoutineReviewStore]:
    """Fire one tainted routine whose bot follows ``script``; returns the Reports in the bot's main chat."""
    clock = FakeClock(NOW)
    events, talk, bots = EventHub(cfg), TalkStore(cfg), BotStore(cfg)
    model = ScriptedTeamModel({"Tidy": script})
    routines, runs, store = RoutineStore(cfg, talk, clock=clock), RoutineRunStore(cfg, clock=clock), RoutineReviewStore(cfg)
    hooks = RoutineHooks(talk, events, runs, routines, clock=clock,
                         review=RoutineReviewKit(StoreRoutineReads(routines, store), store))
    cards = ApprovalStore(cfg)
    runner = TurnRunner(cfg, bots, talk, events, DeskFactory(cfg), model, ActivityBoard(),
                        approvals=ApprovalWiring(cards, SessionOks()), routines=hooks)
    hooks.attach(runner, cards, bots)
    await routines.create(user_id, RoutineDraft(bot_id=bot_id, name="Tidy", instructions=INSTRUCTIONS,
                                                schedule=SCHEDULE, created_by="user", tainted=True))
    scheduler = RoutineScheduler(cfg, clock=clock, launcher=RoutineLauncher(talk, runner, runs, events), runs=runs,
                                 routines=routines, turns=runner, bots=bots, hooks=hooks)
    clock.now = NOW + timedelta(minutes=9)
    await scheduler.tick()
    await wait_idle(runner)
    thread, _ = await talk.ensure_main_thread(user_id, bot_id)
    messages = await talk.list_messages(user_id, thread.id)
    return [ReportBody(**json.loads(m.body)) for m in messages if m.kind == "report"], store


def test_skipped_lines_words():
    assert skipped_lines(()) == ""
    assert skipped_lines(("Delete note “A”", "")) == f"{SKIPPED_HEADING}\n- Delete note “A”\n- A change"


async def test_a_report_lists_skipped_titles_and_carries_their_ids(cfg):
    user_id, bot_id = await _rig(cfg)
    reports, store = await _fire(cfg, user_id, bot_id, _skipping("Tidied the tasks."))
    [skip] = await store.open_skips(user_id)
    [report] = reports
    assert report.skip_ids == [skip.id]
    assert report.text.startswith("Tidied the tasks.")
    assert report.text.endswith(skipped_lines((skip.step.title,)))
    assert SKIPPED_HEADING in report.text and skip.step.title in report.text


async def test_a_quiet_reply_with_skips_still_reports(cfg):
    user_id, bot_id = await _rig(cfg)
    reports, store = await _fire(cfg, user_id, bot_id, _skipping("[nothing new]"))
    [skip] = await store.open_skips(user_id)
    [report] = reports
    assert report.skip_ids == [skip.id] and "nothing new" not in report.text
    assert report.text == skipped_lines((skip.step.title,)) and report.headline == "Tidy"


async def test_a_quiet_reply_with_no_skips_still_stays_quiet(cfg):
    user_id, bot_id = await _rig(cfg)
    reports, store = await _fire(cfg, user_id, bot_id, [[TextDelta("[nothing new]"), TurnDone("end_turn")]])
    assert reports == [] and await store.open_skips(user_id) == ()



def test_a_long_reply_gives_way_to_the_skipped_list():
    body = ReportBody(source="routine", headline="Tidy", text="x" * REPORT_TEXT_MAX_CHARS, routine_name="Tidy")
    out = with_skips(body, ["s1"], ["Delete note “A”"], quiet=False)
    assert len(out.text) <= REPORT_TEXT_MAX_CHARS and out.text.endswith(skipped_lines(["Delete note “A”"]))
    assert out.skip_ids == ["s1"] and with_skips(body, [], [], quiet=False) == body


async def test_a_report_with_skips_is_posted_past_the_hourly_cap(cfg):
    user_id, bot_id = await _rig(cfg)
    talk = TalkStore(cfg)
    thread, _ = await talk.ensure_main_thread(user_id, bot_id)
    earlier = ReportBody(source="routine", headline="Earlier", text="Earlier run.").model_dump_json()
    for _ in range(REPORTS_PER_BOT_PER_HOUR):
        await talk.add_message(user_id, thread.id, "bot", earlier, kind="report", author_bot_id=bot_id)
    reports, store = await _fire(cfg, user_id, bot_id, _skipping("[nothing new]"))
    [skip] = await store.open_skips(user_id)
    assert [r.skip_ids for r in reports if r.skip_ids] == [[skip.id]]
