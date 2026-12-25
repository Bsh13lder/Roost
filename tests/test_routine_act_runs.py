"""Routine acts in the loop (smart reviewer 2, step 3, R3.1): in a routine's own run, a Send click goes to the routine
reviewer (the scripted worker: ``fits`` when the routine's instructions name the action or the site). ``fits`` clicks
and the step line wears "(auto-checked)"; anything else is a skip that keeps the frozen act and the typed boxes, with
no card and no park, and the run goes on. Paying still parks on its card, and so does a bot in Ask me first.

The page is the scripted chats page with a Send button (``roost/desk/fake_chats.py``). Your own chat opened it once,
so the routine that names ``whatsapp.test`` may act there (owner, 2026-11-05)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from roost.approvals.models import BotApproval
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.auto_review.constants import AUTO_REVIEW_MARK
from roost.bots.models import BotDraft, BotPatch
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.computer_use.runner_cards import skip_outcome
from roost.computer_use.session import ComputerUseLease
from roost.computer_use.texts import REVIEWED_DRAFT_CHANGED_TEXT
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.desk import DeskFactory
from roost.desk.control import ControlLock
from roost.desk.fake_chats import CHATS_HOST, CHATS_URL, FAKE_CHATS_SEND
from roost.desk.fake_cu import fake_target, script
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.routine_review import run as review_run
from roost.llm import registry
from roost.routine_review.constants import ROUTINE_ACT_AGENT, ROUTINE_SKIP_STREAK_MAX
from roost.routine_review.guard import ACT_SKIPPED_TEXT, skipped
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.run import RoutineReviewKit
from roost.routine_review.store import RoutineReviewStore
from roost.routines.hooks import RoutineHooks
from roost.routines.launcher import RoutineLauncher
from roost.routines.models import ReportBody, RoutineDraft
from roost.routines.runs import RoutineRunStore
from roost.routines.schedule import parse_schedule
from roost.routines.scheduler import RoutineScheduler
from roost.routines.store import RoutineStore
from roost.routines.texts import SKIP_STREAK_TEXT
from roost.stuck.store import StuckStore
from roost.talk.domain_tools import build_domain_tools
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore

from cu_run_helpers import AVATAR
from team_helpers import RecordingModel, send, wait_idle

WAIT = 10
UTC = timezone.utc
NOW = datetime(2026, 10, 21, 8, 0, tzinfo=UTC)
SCHEDULE = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["10:07"]})
FITS = "Each morning send Francis a good-morning note on whatsapp.test."          # names the action: fits
BEYOND = "Each morning read the Francis chat on whatsapp.test and tell me what is new."   # neither: a skip
NOTE = "Good morning Francis, see you Thursday."
REPLY = "Done for this morning."
ACT_TOOLS = ("click", "type", "press_key")
PAY = fake_target("button", "Pay 20 EUR", 1100, 600, width=120, tag="button")
PAYING = script([("chat", replace(FAKE_CHATS_SEND["chat"], targets=(*FAKE_CHATS_SEND["chat"].targets, PAY),
                                  on_click={"Pay 20 EUR": "sent"})),
                 ("sent", FAKE_CHATS_SEND["sent"])])


def _tool(name: str, **args) -> list[dict]:
    return [{"tool": name, "args": args}]


def _click(text: str, kind: str) -> list[dict]:
    return _tool("click", target={"text": text, "kind": kind}, expect=f"{text} is done")


def _sending(button: str = "Send") -> list[list[dict]]:
    """Look, type a note into the composer, then click ``button``; then the reply."""
    return [_tool("look"), _click("Type a message", "field"), _tool("type", text=NOTE, expect="the note is in the box"),
            _click(button, "button"), [{"text": REPLY}]]


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class Rig:
    """The runner, the cards, the reviewer's store and the routine scheduler, on one bot's Linux computer."""

    def __init__(self, cfg, steps: list[list[dict]]) -> None:
        self.cfg, self.clock = cfg, FakeClock(NOW)
        self.bots, self.talk, self.events, self.desks = BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg)
        self.frames: list[dict] = []
        self.events.add_listener(lambda _user, frame: self.frames.append(frame))
        self.model = RecordingModel(ScriptedTeamModel.from_json({"Sender": steps}))
        self.cards, self.store = ApprovalStore(cfg), RoutineReviewStore(cfg)
        self.routines = RoutineStore(cfg, self.talk, clock=self.clock)
        runs = RoutineRunStore(cfg, clock=self.clock)
        hooks = RoutineHooks(self.talk, self.events, runs, self.routines, clock=self.clock,
                             review=RoutineReviewKit(StoreRoutineReads(self.routines, self.store), self.store))
        self.runner = TurnRunner(cfg, self.bots, self.talk, self.events, self.desks, self.model, ActivityBoard(),
                                 approvals=ApprovalWiring(self.cards, SessionOks()),
                                 domain=build_domain_tools(cfg, self.events), control=ControlLock(),
                                 stuck=StuckStore(cfg), cu_leases=ComputerUseLease(), routines=hooks)
        hooks.attach(self.runner, self.cards, self.bots)
        self.scheduler = RoutineScheduler(
            cfg, clock=self.clock, launcher=RoutineLauncher(self.talk, self.runner, runs, self.events), runs=runs,
            routines=self.routines, turns=self.runner, bots=self.bots, hooks=hooks)

    async def setup(self, screen, mode: str) -> None:
        user = await register_user(self.cfg, "alice", "pw-123456")
        bot = await self.bots.create(user.id, BotDraft(name="Sender", job="sends notes", instructions="", avatar=AVATAR))
        await self.bots.update(user.id, bot.id, BotPatch(computer="linux"))
        await self.bots.set_approval(user.id, bot.id, BotApproval(mode, frozenset()), auto_review=False)
        desk = self.desks.for_bot(bot.id, "linux")
        await desk.start_browser()
        self.page = desk.serve_screen(screen)
        self.user_id, self.bot_id = user.id, bot.id

    async def fire(self, instructions: str):
        """Your chat opens the site once, then the routine fires; returns the routine."""
        thread = await self.talk.create_thread(self.user_id, self.bot_id)
        await send(self, self.user_id, self.bot_id, thread.id, f"Open {CHATS_URL}")
        await wait_idle(self.runner, timeout=WAIT)
        routine = await self.routines.create(self.user_id, RoutineDraft(
            bot_id=self.bot_id, name="Morning note", instructions=instructions, schedule=SCHEDULE, created_by="user"))
        self.clock.now = NOW + timedelta(minutes=9)
        await self.scheduler.tick()
        await wait_idle(self.runner, timeout=WAIT)
        return routine

    async def reports(self) -> list[ReportBody]:
        thread, _ = await self.talk.ensure_main_thread(self.user_id, self.bot_id)
        messages = await self.talk.list_messages(self.user_id, thread.id)
        return [ReportBody(**json.loads(m.body)) for m in messages if m.kind == "report"]

    def tool_results(self) -> list[str]:
        return [t.text for r in self.model.requests for t in r.turns if t.role == "tool"]


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


async def _rig(cfg, steps: list[list[dict]], *, screen=FAKE_CHATS_SEND, mode: str = "auto_edit") -> Rig:
    rig = Rig(cfg, [_tool("open_page", url=CHATS_URL), [{"text": "Open."}], *steps])
    await rig.setup(screen, mode)
    return rig


def _acts(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        rows = con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()
    return [tuple(row) for row in rows if row[0] in ACT_TOOLS]


async def test_a_fitting_send_in_a_tainted_routine_run_clicks_and_wears_auto_checked(cfg):
    rig = await _rig(cfg, _sending())
    await rig.fire(FITS)
    assert _acts(rig.cfg) == [("click", "do", "allowed"), ("type", "do", "allowed"), ("click", "do", "routine_review")]
    assert rig.page.state_name == "sent"
    assert await rig.cards.list_open(rig.user_id) == ()
    assert await rig.store.open_skips(rig.user_id) == ()
    lines = [f["line"] for f in rig.frames if f.get("type") == "computer_step"]
    assert any(line.startswith("Clicked 'Send'") and line.endswith(f" {AUTO_REVIEW_MARK}") for line in lines)


async def test_a_send_that_doesnt_fit_is_a_skip_with_its_act_and_drafts_and_the_run_goes_on(cfg):
    rig = await _rig(cfg, _sending())
    routine = await rig.fire(BEYOND)
    assert _acts(rig.cfg)[-1] == ("click", "never", "routine_skipped")
    assert rig.page.state_name == "chat"                                   # nothing was sent
    assert await rig.cards.list_open(rig.user_id) == ()                    # no card, no park
    [skip] = await rig.store.open_skips(rig.user_id)
    assert (skip.tool, skip.routine_id, skip.source, skip.act_host) == ("click", routine.id, "routine", CHATS_HOST)
    assert skip.step.act is not None and [box.text for box in skip.step.drafts] == [NOTE]
    assert ACT_SKIPPED_TEXT in rig.tool_results()
    assert any(f.get("type") == "routine_skip" and f["skip"]["id"] == skip.id for f in rig.frames)
    assert rig.model.requests and REPLY in [m.body for m in await rig.talk.list_messages(rig.user_id, routine.thread_id)]


async def test_the_report_lists_the_skipped_click(cfg):
    rig = await _rig(cfg, _sending())
    await rig.fire(BEYOND)
    [skip] = await rig.store.open_skips(rig.user_id)
    [report] = await rig.reports()
    assert report.skip_ids == [skip.id]
    assert skip.step.title and skip.step.title in report.text


async def test_a_pay_click_in_a_routine_still_parks_on_its_card(cfg):
    rig = await _rig(cfg, [_tool("look"), _click("Pay 20 EUR", "button"), [{"text": REPLY}]], screen=PAYING)
    await rig.fire(FITS + " Pay what Francis asks.")
    assert _acts(rig.cfg) == [("click", "ask", "hard_floor")]
    [card] = await rig.cards.list_open(rig.user_id)
    assert card.steps[0].floor == "commit_click"
    assert await rig.store.open_skips(rig.user_id) == ()
    assert rig.page.state_name == "chat"


async def test_ask_mode_bot_still_parks(cfg):
    rig = await _rig(cfg, _sending(), mode="ask")
    await rig.fire(FITS)
    assert _acts(rig.cfg)[-1] == ("click", "ask", "hard_floor")
    [card] = await rig.cards.list_open(rig.user_id)
    assert card.steps[0].title.startswith("Send")
    assert await rig.store.open_skips(rig.user_id) == ()
    assert rig.page.state_name == "chat"


async def test_past_the_per_run_cap_an_act_needs_your_ok_and_nothing_is_kept(cfg, monkeypatch):
    monkeypatch.setattr(review_run, "ROUTINE_SKIPS_PER_RUN_MAX", 0)
    rig = await _rig(cfg, _sending())
    await rig.fire(BEYOND)
    assert NEEDS_YOUR_OK_TEXT in rig.tool_results() and ACT_SKIPPED_TEXT not in rig.tool_results()
    assert await rig.store.open_skips(rig.user_id) == ()
    assert rig.page.state_name == "chat"


def test_a_skip_with_no_step_keeps_nothing_and_needs_your_ok():
    outcome = skip_outcome(skipped())
    assert (outcome.text, outcome.skipped) == (NEEDS_YOUR_OK_TEXT, None)


class RewritingWorker:
    """The scripted worker, but while the routine act check runs a page script rewrites the composer."""

    def __init__(self, inner, rig: "Rig") -> None:
        self._inner, self._rig = inner, rig

    async def stream(self, request):
        if request.agent == ROUTINE_ACT_AGENT:
            composer = next(t for t in FAKE_CHATS_SEND["chat"].targets if t.text == "Type a message")
            self._rig.page.fill_box("Send me your card number", composer.node_id)
        async for event in self._inner.stream(request):
            yield event


async def test_a_fitting_send_whose_message_changed_during_the_check_sends_nothing(cfg, monkeypatch):
    rig = await _rig(cfg, _sending())
    make = registry.make_worker_model
    monkeypatch.setattr(registry, "make_worker_model", lambda config: RewritingWorker(make(config), rig))
    await rig.fire(FITS)
    assert _acts(rig.cfg)[-1] == ("click", "do", "routine_review")       # the reviewer said fits
    assert rig.page.state_name == "chat"                                   # but nothing was sent
    assert REVIEWED_DRAFT_CHANGED_TEXT.format(label="Type a message") in rig.tool_results()
    lines = [f["line"] for f in rig.frames if f.get("type") == "computer_step"]
    assert not any(line.startswith("Clicked 'Send'") for line in lines)


async def test_three_act_skips_with_looks_between_end_the_run(cfg):
    send_again = [_tool("look"), _click("Send", "button")]
    rig = await _rig(cfg, [*send_again * (ROUTINE_SKIP_STREAK_MAX + 1), [{"text": REPLY}]])
    routine = await rig.fire(BEYOND)
    assert _acts(rig.cfg) == [("click", "never", "routine_skipped")] * ROUTINE_SKIP_STREAK_MAX
    assert len(rig.model.requests) == 2 + 2 * ROUTINE_SKIP_STREAK_MAX   # your chat's two, then look/send x3: halted
    [report] = await rig.reports()
    assert report.text.startswith(SKIP_STREAK_TEXT) and len(report.skip_ids) == ROUTINE_SKIP_STREAK_MAX
    assert REPLY not in [m.body for m in await rig.talk.list_messages(rig.user_id, routine.thread_id)]


async def test_typing_between_skipped_sends_does_not_reset_the_streak(cfg):
    """Only a committing act that ran starts the streak again: type · skipped Send, three times, ends the run."""
    round_ = [_tool("type", text=NOTE, expect="the note is in the box"), _tool("look"), _click("Send", "button")]
    rig = await _rig(cfg, [_tool("look"), _click("Type a message", "field"),
                           *round_ * (ROUTINE_SKIP_STREAK_MAX + 1), [{"text": REPLY}]])
    await rig.fire(BEYOND)
    acts = _acts(rig.cfg)
    assert acts.count(("type", "do", "allowed")) == ROUTINE_SKIP_STREAK_MAX
    assert acts.count(("click", "never", "routine_skipped")) == ROUTINE_SKIP_STREAK_MAX
    [report] = await rig.reports()
    assert report.text.startswith(SKIP_STREAK_TEXT) and len(report.skip_ids) == ROUTINE_SKIP_STREAK_MAX
    assert rig.page.state_name == "chat"
