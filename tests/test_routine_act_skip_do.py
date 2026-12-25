"""Do it and Always on a skipped routine click (smart reviewer 2, Task 5, R3.1 / R3.3).

A routine's Send click the reviewer did not run is kept as a skip with its frozen act. Do it re-runs it through the
card re-run path: the page is resolved again and only the same control is clicked, the typed boxes must still hold
the text the skip showed, the fence widens only to the stored host, and the audit reason is ``skip_done``. A page
that moved on, or a changed draft, ends the skip ``failed`` with the re-run's own words. Always stores "send on
<site>" for the routine (the site as the fence reads it: ``www.`` dropped) and the reviewer then reads it. Only
``skip_done`` runs an act from a skip, an Open-card step never runs from one, and a handoff skip has no Always."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest

from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import PendingCall
from roost.computer_use.reruns import ScreenReruns
from roost.computer_use.runner_typing import DRAFT_CHANGED_TEXT
from roost.computer_use.session import ComputerUseLease
from roost.computer_use.texts import CHANGED_TEXT
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk.control import ControlLock
from roost.desk.fake_chats import CHATS_HOST
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.routine_review.guard import RoutinePage, act_facts
from roost.routine_review.models import skip_as_card, skip_out
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.act_rules import act_kind_of
from roost.routine_review.service import (
    SKIP_NO_ALWAYS_TEXT, RoutineReviewService, SkipNoAlways, SkipUnreadable, allowance_key, runnable,
)
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.talk.gate import Gate

from cu_run_helpers import SHOP
from team_helpers import make_bot
from test_routine_act_runs import BEYOND, NOTE, _acts, _rig, _sending

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
PASSWORD = "pw-123456"
UPWORK = "www.upwork.com"


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


def _service(rig) -> tuple[RoutineReviewService, ApprovedCalls]:
    gate = Gate(rig.cfg)
    screen = ScreenReruns(rig.cfg, rig.bots, rig.desks, gate, rig.events, ComputerUseLease(), ControlLock())
    executor = ApprovedCalls(rig.runner.domain, gate, rig.talk, rig.events, screen=screen)
    return RoutineReviewService(rig.store, executor, rig.events, rig.routines), executor


async def _skipped(cfg):
    """A routine run typed a note and its Send click was skipped; returns the rig, the routine and the skip."""
    rig = await _rig(cfg, _sending())
    routine = await rig.fire(BEYOND)
    [skip] = await rig.store.open_skips(rig.user_id)
    assert rig.page.state_name == "chat" and skip.step.act is not None
    return rig, routine, skip


def _desk(rig):
    return rig.desks.for_bot(rig.bot_id, "linux")


async def test_do_on_an_act_skip_reruns_the_same_control_and_audits_skip_done(cfg):
    rig, _, skip = await _skipped(cfg)
    service, _ = _service(rig)
    done = await service.do(rig.user_id, skip.id)
    assert done is not None and done.skip.state == "done"
    assert rig.page.state_name == "sent"
    assert _acts(rig.cfg)[-1] == ("click", "do", "skip_done")
    assert ("click", "do", "approved") not in _acts(rig.cfg)
    assert _desk(rig).guard_fences[-1].allows(CHATS_HOST)
    assert (await rig.store.get_skip(rig.user_id, skip.id)).state == "done"


async def test_do_after_the_page_moved_on_fails_cleanly_and_ends_failed(cfg):
    rig, _, skip = await _skipped(cfg)
    other = _desk(rig).serve_screen(SHOP)
    service, _ = _service(rig)
    done = await service.do(rig.user_id, skip.id)
    assert done is not None and done.skip.state == "failed" and done.text == CHANGED_TEXT
    assert other.state_name == next(iter(SHOP)) and rig.page.state_name == "chat"
    assert ("click", "do", "skip_done") not in _acts(rig.cfg)
    assert (await rig.store.get_skip(rig.user_id, skip.id)).state == "failed"


async def test_a_changed_draft_fails_the_do(cfg):
    rig, _, skip = await _skipped(cfg)
    [box] = skip.step.drafts
    assert box.text == NOTE and box.node is not None
    rig.page.fill_box("Something else entirely", box.node)
    service, _ = _service(rig)
    done = await service.do(rig.user_id, skip.id)
    assert done is not None and done.skip.state == "failed"
    assert done.text == DRAFT_CHANGED_TEXT.format(label=box.label)
    assert rig.page.state_name == "chat"


async def test_always_on_an_act_skip_stores_send_on_its_host_and_the_reviewer_then_reads_it(cfg):
    rig, routine, skip = await _skipped(cfg)
    service, _ = _service(rig)
    pair = await service.allow_and_do(rig.user_id, skip.id)
    assert pair is not None
    allowance, done = pair
    assert (allowance.tool, allowance.host) == ("act:send", CHATS_HOST)
    assert allowance.words == f"Allowed by you: send on {CHATS_HOST}"
    assert done.skip.state == "done" and rig.page.state_name == "sent"
    page = await StoreRoutineReads(rig.routines, rig.store).page(rig.user_id, routine.id)
    assert page is not None and allowance.words in page.allowances


async def _www_skip(rig, routine, skip):
    """The same frozen act, but resolved on www.upwork.com (the raw host a page reports)."""
    act = {**skip.step.act, "host": UPWORK, "url": f"https://{UPWORK}/messages"}
    step = replace(skip.step, act=act)
    return await rig.store.add_skip(rig.user_id, bot_id=rig.bot_id, routine_id=routine.id, run_id="run-www",
                                    thread_id=routine.thread_id, step=step)


async def test_a_www_host_is_kept_and_allowed_as_its_site_on_both_sides(cfg):
    rig, routine, skip = await _skipped(cfg)
    www = await _www_skip(rig, routine, skip)
    assert www.act_host == "upwork.com"
    service, _ = _service(rig)
    allowance, done = await service.allow_and_do(rig.user_id, www.id)
    assert (allowance.host, allowance.words) == ("upwork.com", "Allowed by you: send on upwork.com")
    assert done.skip.state == "failed" and done.text == CHANGED_TEXT     # the page is on whatsapp: nothing clicked
    facts = act_facts(RoutinePage("Send notes", (allowance.words,), (), www.step))
    assert facts is not None and facts.host == "upwork.com"


async def test_an_act_step_never_runs_from_a_skip_without_skip_done(cfg):
    rig, _, skip = await _skipped(cfg)
    _, executor = _service(rig)
    card = skip_as_card(skip)
    for reason in ("approved", "plan_accepted"):
        outcome = await executor.run(rig.user_id, card, skip.step, reason=reason)
        assert not outcome.ok
    assert rig.page.state_name == "chat"
    assert ("click", "do", "approved") not in _acts(rig.cfg)
    opening = PendingCall(tool="open_page", arguments={"url": "https://evil.test/"}, topic=None, title="Open",
                          floor="new_site")
    assert not (await executor.run(rig.user_id, card, opening, reason="skip_done")).ok


# --- the route: Always on a handoff skip ------------------------------------------------------------------------------


@asynccontextmanager
async def _signed_in(app, username):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test") as client:
        assert (await client.post("/api/auth/login", json={"username": username, "password": PASSWORD},
                                  headers=ORIGIN)).status_code == 200
        yield client


async def test_allow_on_a_handoff_skip_is_409(cfg):
    app = create_app(cfg)
    user = await register_user(cfg, "alice", PASSWORD)
    bot = await make_bot(cfg, user.id, "Tidy")
    routine = await app.state.routine_store.create(user.id, RoutineDraft(
        bot_id=bot.id, name="Morning tidy", instructions="Tidy my notes.",
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}), created_by="user"))
    step = PendingCall(tool="delete_note", arguments={"note": "Packing list"}, topic=None, title="Delete note")
    store = app.state.routine_review_store
    skip = await store.add_skip(user.id, bot_id=bot.id, routine_id=routine.id, run_id="r1",
                                thread_id=routine.thread_id, step=step, source="handoff")
    assert skip_out(skip).may_allow is False
    with pytest.raises(SkipNoAlways):
        await app.state.routine_review.allow_and_do(user.id, skip.id)
    async with _signed_in(app, "alice") as client:
        answer = await client.post(f"/api/routine-skips/{skip.id}/allow", headers=ORIGIN)
    assert answer.status_code == 409
    assert answer.json()["detail"] == SKIP_NO_ALWAYS_TEXT
    assert (await store.get_skip(user.id, skip.id)).state == "open"
    assert await store.live_allowances(user.id, routine.id) == ()
    async with _signed_in(app, "alice") as client:
        done = await client.post(f"/api/routine-skips/{skip.id}/do", headers=ORIGIN)
    assert done.status_code == 200
    body = done.json()
    assert body["skip"]["state"] == "failed" and body["text"]     # no such note: the handler's own words say why


# --- a kept act that can't be read is never run -----------------------------------------------------------------------


async def test_an_act_skip_whose_act_cant_be_read_is_unreadable_and_has_no_always(cfg):
    rig, routine, skip = await _skipped(cfg)
    broken = await rig.store.add_skip(rig.user_id, bot_id=rig.bot_id, routine_id=routine.id, run_id="run-x",
                                      thread_id=routine.thread_id, step=replace(skip.step, act={"host": 1}))
    assert broken.act_host is None and not runnable(broken) and skip_out(broken).may_allow is False
    assert act_kind_of(broken.step) is None and act_kind_of(replace(skip.step, act=None)) is None
    assert allowance_key(replace(skip, step=replace(skip.step, act={"host": 1}))) is None
    service, _ = _service(rig)
    with pytest.raises(SkipUnreadable):
        await service.do(rig.user_id, broken.id)
    assert (await rig.store.get_skip(rig.user_id, broken.id)).state == "open"
    assert not runnable(replace(skip, tool="type"))                  # the stored call is not the skip's own tool
