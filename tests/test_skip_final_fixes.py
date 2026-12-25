"""The final review's skip fixes (smart reviewer 2, 2026-11-26).

- A skipped click whose Send would also send text no card showed (``drafts_cut``) can never run from the skip: Do it
  and Always answer 409 with plain words, the skip stays open, and its wire form says ``can_do: false`` (the clients
  then offer only Dismiss). Its rows carry every box it would send and the "Not shown" row.
- Always on a routine that already holds ``ROUTINE_ALLOWANCES_PER_ROUTINE_MAX`` allowances is 409 with plain words
  before the skip is claimed; an allowance that only replaces one of the same kind still works."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest

from roost.approvals.rows import DRAFT_ROW_KEY, DRAFTS_CUT_KEY, DRAFTS_CUT_LABEL, with_rows
from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.app import create_app
from roost.routine_review.constants import ROUTINE_ALLOWANCES_PER_ROUTINE_MAX
from roost.routine_review.models import skip_out
from roost.routine_review.service import (
    SKIP_ALLOWANCES_FULL_TEXT, SKIP_NOT_SHOWN_TEXT, SkipAllowancesFull, SkipNotShown, runnable,
)
from test_routine_act_skip_do import _service, _skipped
from test_routine_act_runs import NOTE

ORIGIN = {"Origin": "http://127.0.0.1:18800"}


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


@asynccontextmanager
async def _client(cfg):
    app = create_app(cfg)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test") as client:
        assert (await client.post("/api/auth/login", json={"username": "alice", "password": "pw-123456"},
                                  headers=ORIGIN)).status_code == 200
        yield client


async def _cut_skip(rig, routine, skip):
    step = with_rows(replace(skip.step, drafts_cut=True))
    assert step is not None
    return await rig.store.add_skip(rig.user_id, bot_id=rig.bot_id, routine_id=routine.id, run_id="run-cut",
                                    thread_id=routine.thread_id, step=step)


async def test_an_act_skip_shows_its_boxes_and_says_it_can_run(cfg):
    _, _, skip = await _skipped(cfg)
    out = skip_out(skip)
    assert out.can_do is True and runnable(skip)
    drafts = [row for row in out.rows if row.key.startswith(DRAFT_ROW_KEY)]
    assert [row.value for row in drafts] == [NOTE]


async def test_a_cut_send_never_runs_from_its_skip(cfg):
    rig, routine, skip = await _skipped(cfg)
    cut = await _cut_skip(rig, routine, skip)
    out = skip_out(cut)
    assert not runnable(cut) and out.can_do is False and out.may_allow is False
    assert any(row.key == DRAFTS_CUT_KEY and row.label == DRAFTS_CUT_LABEL for row in out.rows)
    service, _ = _service(rig)
    with pytest.raises(SkipNotShown):
        await service.do(rig.user_id, cut.id)
    with pytest.raises(SkipNotShown):
        await service.allow_and_do(rig.user_id, cut.id)
    async with _client(cfg) as client:
        for action in ("do", "allow"):
            answer = await client.post(f"/api/routine-skips/{cut.id}/{action}", headers=ORIGIN)
            assert (answer.status_code, answer.json()["detail"]) == (409, SKIP_NOT_SHOWN_TEXT)
        listed = (await client.get(f"/api/routine-skips?ids={cut.id}")).json()["skips"]
        assert listed[0]["can_do"] is False
        assert (await client.post(f"/api/routine-skips/{cut.id}/dismiss", headers=ORIGIN)).status_code == 200
    assert rig.page.state_name == "chat"                                     # nothing was sent
    assert await rig.store.live_allowances(rig.user_id, routine.id) == ()


async def _fill_allowances(rig, routine) -> None:
    for n in range(ROUTINE_ALLOWANCES_PER_ROUTINE_MAX):
        await rig.store.add_allowance(rig.user_id, routine.id, "act:send", host=f"site{n}.example.com")


async def test_always_on_a_full_routine_is_409_before_the_skip_is_claimed(cfg):
    rig, routine, skip = await _skipped(cfg)
    await _fill_allowances(rig, routine)
    service, _ = _service(rig)
    with pytest.raises(SkipAllowancesFull):
        await service.allow_and_do(rig.user_id, skip.id)
    async with _client(cfg) as client:
        answer = await client.post(f"/api/routine-skips/{skip.id}/allow", headers=ORIGIN)
    assert (answer.status_code, answer.json()["detail"]) == (409, SKIP_ALLOWANCES_FULL_TEXT)
    assert str(ROUTINE_ALLOWANCES_PER_ROUTINE_MAX) in SKIP_ALLOWANCES_FULL_TEXT
    assert (await rig.store.get_skip(rig.user_id, skip.id)).state == "open"
    assert rig.page.state_name == "chat"
    assert len(await rig.store.live_allowances(rig.user_id, routine.id)) == ROUTINE_ALLOWANCES_PER_ROUTINE_MAX


async def test_always_that_replaces_one_of_the_same_kind_still_works_when_full(cfg):
    rig, routine, skip = await _skipped(cfg)
    for n in range(ROUTINE_ALLOWANCES_PER_ROUTINE_MAX - 1):
        await rig.store.add_allowance(rig.user_id, routine.id, "act:send", host=f"site{n}.example.com")
    await rig.store.add_allowance(rig.user_id, routine.id, "act:send", host=skip.act_host)
    service, _ = _service(rig)
    pair = await service.allow_and_do(rig.user_id, skip.id)
    assert pair is not None and pair[1].skip.state == "done"
    assert len(await rig.store.live_allowances(rig.user_id, routine.id)) == ROUTINE_ALLOWANCES_PER_ROUTINE_MAX


# --- past the run's skip cap the reviewer is not asked ----------------------------------------------------------------


async def test_past_the_runs_skip_cap_the_reviewer_is_not_asked(cfg, monkeypatch):
    from roost.routine_review.store import RoutineReviewStore
    from roost.talk.verdict import TAINTED_CHANGE_TEXT
    from test_routine_review_gate import Saying, _call, _routine_rig, _runner, _task

    monkeypatch.setattr("roost.routine_review.run.ROUTINE_SKIPS_PER_RUN_MAX", 2)
    monkeypatch.setattr("roost.routine_review.guard.ROUTINE_SKIPS_PER_RUN_MAX", 2)
    user_id, bot_id, routine = await _routine_rig(cfg)
    store, worker = RoutineReviewStore(cfg), Saying("ask")
    runner, domain = _runner(cfg, user_id, bot_id, routine, worker, store=store)
    task_id = await _task(cfg, domain, user_id, bot_id, "Buy milk")
    texts = [await runner.run(_call("delete_task", {"task": task_id}, n)) for n in range(3)]
    assert texts[2] == TAINTED_CHANGE_TEXT
    assert len(worker.requests) == 2                                         # the third call: no model call
    assert await store.count_for_run(user_id, "run-1") == 2
