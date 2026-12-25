"""Do it · Always for this routine · Dismiss on a skipped routine change, and My turn's rows for them (smart
reviewer, Task 6).

A skip is a record change the routine reviewer did not run. Do it runs exactly the stored call through
``ApprovedCalls`` with the reason ``skip_done`` (the only way a tainted ``write_change`` runs from a skip); Always
for this routine stores Roost's own words as an allowance and then does Do it; Dismiss closes it. A closed skip is
409, another user's skip or allowance is 404."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest

from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import ArgRow, PendingCall
from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.events.hub import EventHub
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.routine_review.check import ChangeFacts, check_input
from roost.routine_review.models import skip_as_card
from roost.routine_review.reads import StoreRoutineReads
from roost.routine_review.service import RoutineReviewService, SkipClosed
from roost.routine_review.words import allowance_words
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.talk.domain_tools import RecordContext
from roost.talk.gate import TAINTED_CHANGE_TEXT, Gate
from team_helpers import make_bot

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
PASSWORD = "pw-123456"
SCHEDULE = {"kind": "times", "days": [1], "times": ["10:00"]}


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def app(cfg):
    return create_app(cfg)


@asynccontextmanager
async def signed_in(app, username):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test") as client:
        assert (await client.post("/api/auth/login", json={"username": username, "password": PASSWORD},
                                  headers=ORIGIN)).status_code == 200
        yield client


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


def _delete_note(title: str = "Packing list") -> PendingCall:
    return PendingCall(tool="delete_note", arguments={"note": title}, topic=None, title=f"Delete note “{title}”",
                       rows=(ArgRow("note", "Note", title),))


async def _rig(cfg, app, name="alice"):
    """A user, a bot, a routine, one note and one open skip that would delete that note."""
    user = await register_user(cfg, name, PASSWORD)
    bot = await make_bot(cfg, user.id, "Tidy")
    routine = await app.state.routine_store.create(user.id, RoutineDraft(
        bot_id=bot.id, name="Morning tidy", instructions="Tidy my tasks.", schedule=parse_schedule(SCHEDULE),
        created_by="user"))
    clean = RecordContext(user_id=user.id, bot_id=bot.id, tainted=False)
    await app.state.turns.domain.run("add_note", {"title": "Packing list", "content": "Socks"}, clean)
    skip = await app.state.routine_review_store.add_skip(
        user.id, bot_id=bot.id, routine_id=routine.id, run_id="batch-1", thread_id=routine.thread_id,
        step=_delete_note())
    return user, bot, routine, skip


async def _note_titles(app, user_id: str) -> list[str]:
    return [n.title for n in await app.state.notes.list(user_id)]


async def test_do_runs_exactly_the_stored_call_and_closes_done(cfg, app):
    user, bot, routine, skip = await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        listed = await client.get("/api/routine-skips?state=open")
        assert listed.status_code == 200 and [s["id"] for s in listed.json()["skips"]] == [skip.id]
        response = await client.post(f"/api/routine-skips/{skip.id}/do", headers=ORIGIN)
        assert response.status_code == 200, response.text
        assert response.json()["skip"]["state"] == "done" and response.json()["skip"]["tainted"] is True
        assert await _note_titles(app, user.id) == []
        assert ("delete_note", "do", "skip_done") in _audit(cfg)
        again = await client.post(f"/api/routine-skips/{skip.id}/do", headers=ORIGIN)
        assert again.status_code == 409
        assert (await client.post(f"/api/routine-skips/{skip.id}/dismiss", headers=ORIGIN)).status_code == 409
        assert (await client.post(f"/api/routine-skips/{skip.id}/allow", headers=ORIGIN)).status_code == 409
        assert (await client.get("/api/routine-skips?state=open")).json()["skips"] == []
        by_id = (await client.get(f"/api/routine-skips?ids={skip.id}")).json()["skips"]
        assert [(s["id"], s["state"]) for s in by_id] == [(skip.id, "done")]


async def test_do_without_origin_is_refused(cfg, app):
    _, _, _, skip = await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        assert (await client.post(f"/api/routine-skips/{skip.id}/do")).status_code == 403


async def test_a_failed_do_closes_the_skip_as_failed(cfg, app):
    user, _, _, skip = await _rig(cfg, app)
    clean = RecordContext(user_id=user.id, bot_id=skip.bot_id, tainted=False)
    await app.state.turns.domain.run("delete_note", {"note": "Packing list"}, clean)   # gone before Do it
    async with signed_in(app, "alice") as client:
        response = await client.post(f"/api/routine-skips/{skip.id}/do", headers=ORIGIN)
        assert response.status_code == 200 and response.json()["skip"]["state"] == "failed"


async def test_do_on_a_tainted_change_is_allowed_only_with_the_skip_reason(cfg, app):
    user, _, _, skip = await _rig(cfg, app)
    executor = ApprovedCalls(app.state.turns.domain, Gate(cfg), app.state.talk, EventHub(cfg))
    card = skip_as_card(skip)
    assert card.tainted and card.from_skip
    refused = await executor.run(user.id, card, skip.step)               # a normal Yes on a skip: still refused
    assert (refused.ok, refused.text) == (False, TAINTED_CHANGE_TEXT)
    assert await _note_titles(app, user.id) == ["Packing list"]
    ran = await executor.run(user.id, card, skip.step, reason="skip_done")
    assert ran.ok and await _note_titles(app, user.id) == []


async def test_the_skip_reason_never_runs_a_card_that_is_not_a_skip(cfg, app):
    user, _, _, skip = await _rig(cfg, app)
    executor = ApprovedCalls(app.state.turns.domain, Gate(cfg), app.state.talk, EventHub(cfg))
    card = replace(skip_as_card(skip), from_skip=False)
    outcome = await executor.run(user.id, card, skip.step, reason="skip_done")
    assert not outcome.ok and await _note_titles(app, user.id) == ["Packing list"]


async def test_a_skip_whose_call_cant_be_read_is_never_run(cfg, app, caplog):
    user, bot, routine, _ = await _rig(cfg, app)
    con = sqlite3.connect(get_db_path(cfg))
    try:
        bad = await app.state.routine_review_store.add_skip(
            user.id, bot_id=bot.id, routine_id=routine.id, run_id="batch-1", thread_id=routine.thread_id,
            step=_delete_note())
        con.execute("UPDATE review_skips SET steps = 'enc:v2:garbage' WHERE id = ?", (bad.id,))
        con.commit()
    finally:
        con.close()
    async with signed_in(app, "alice") as client:
        with caplog.at_level(logging.WARNING):
            response = await client.post(f"/api/routine-skips/{bad.id}/do", headers=ORIGIN)
        assert response.status_code == 422 and "Packing list" not in response.text
        assert (await client.post(f"/api/routine-skips/{bad.id}/allow", headers=ORIGIN)).status_code == 422
    assert await _note_titles(app, user.id) == ["Packing list"]
    assert "unreadable" in caplog.text.lower() and "Packing" not in caplog.text
    assert (await app.state.routine_review_store.get_skip(user.id, bad.id)).state == "open"
    assert await app.state.routine_review_store.live_allowances(user.id, routine.id) == ()


async def test_allow_stores_roosts_words_and_runs_it(cfg, app):
    user, _, routine, skip = await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        response = await client.post(f"/api/routine-skips/{skip.id}/allow", headers=ORIGIN)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["skip"]["state"] == "done" and body["allowance"]["words"] == allowance_words("delete_note")
        assert await _note_titles(app, user.id) == []
        listed = (await client.get(f"/api/routines/{routine.id}/allowances")).json()["allowances"]
        assert [a["words"] for a in listed] == [allowance_words("delete_note")]
        gone = await client.delete(f"/api/routines/{routine.id}/allowances/{listed[0]['id']}", headers=ORIGIN)
        assert gone.status_code == 204
        assert (await client.get(f"/api/routines/{routine.id}/allowances")).json()["allowances"] == []
        again = await client.delete(f"/api/routines/{routine.id}/allowances/{listed[0]['id']}", headers=ORIGIN)
        assert again.status_code == 404


async def test_allow_keeps_the_allowance_when_the_run_fails(cfg, app):
    user, _, routine, skip = await _rig(cfg, app)
    clean = RecordContext(user_id=user.id, bot_id=skip.bot_id, tainted=False)
    await app.state.turns.domain.run("delete_note", {"note": "Packing list"}, clean)
    async with signed_in(app, "alice") as client:
        response = await client.post(f"/api/routine-skips/{skip.id}/allow", headers=ORIGIN)
        assert response.status_code == 200 and response.json()["skip"]["state"] == "failed"
    live = await app.state.routine_review_store.live_allowances(user.id, routine.id)
    assert [a.tool for a in live] == ["delete_note"]


async def test_dismiss_closes_it_and_runs_nothing(cfg, app):
    user, _, _, skip = await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        response = await client.post(f"/api/routine-skips/{skip.id}/dismiss", headers=ORIGIN)
        assert response.status_code == 200 and response.json()["skip"]["state"] == "dismissed"
    assert await _note_titles(app, user.id) == ["Packing list"]


async def test_another_users_skip_or_allowance_is_404(cfg, app):
    _, _, routine, skip = await _rig(cfg, app)
    allowance = await app.state.routine_review_store.add_allowance(skip.user_id, routine.id, "delete_note")
    await register_user(cfg, "bob", PASSWORD)
    async with signed_in(app, "bob") as client:
        for action in ("do", "allow", "dismiss"):
            assert (await client.post(f"/api/routine-skips/{skip.id}/{action}", headers=ORIGIN)).status_code == 404
        assert (await client.get(f"/api/routine-skips?ids={skip.id}")).json()["skips"] == []
        assert (await client.get("/api/routine-skips?state=open")).json()["skips"] == []
        assert (await client.get(f"/api/routines/{routine.id}/allowances")).status_code == 404
        gone = await client.delete(f"/api/routines/{routine.id}/allowances/{allowance.id}", headers=ORIGIN)
        assert gone.status_code == 404
    assert (await app.state.routine_review_store.get_skip(skip.user_id, skip.id)).state == "open"
    assert len(await app.state.routine_review_store.live_allowances(skip.user_id, routine.id)) == 1


async def test_the_list_refuses_a_bad_state_or_too_many_ids(cfg, app):
    await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        assert (await client.get("/api/routine-skips?state=done")).status_code == 422
        many = ",".join(f"id{n}" for n in range(500))
        assert (await client.get(f"/api/routine-skips?ids={many}")).status_code == 422


async def test_the_reviewer_reads_allowances_as_consent(cfg, app):
    user, _, routine, skip = await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        assert (await client.post(f"/api/routine-skips/{skip.id}/allow", headers=ORIGIN)).status_code == 200
    reads = StoreRoutineReads(app.state.routine_store, app.state.routine_review_store)
    page = await reads.page(user.id, routine.id)
    assert page is not None and page.allowances == (allowance_words("delete_note"),)
    facts = ChangeFacts(page.instructions, page.allowances, page.answers, "delete_note", "Delete note", (), "")
    assert allowance_words("delete_note") in check_input(facts)


async def test_my_turn_lists_open_skips(cfg, app):
    _, bot, routine, skip = await _rig(cfg, app)
    async with signed_in(app, "alice") as client:
        body = (await client.get("/api/my-turn")).json()
        assert not [r for r in body["rows"] if r["kind"] == "routine_skip"]
        assert body["blocked"] == [{
            "id": skip.id, "bot_id": bot.id, "source": "routine", "title": "Delete note “Packing list”",
            "where": "Morning tidy", "thread_id": routine.thread_id, "may_allow": True, "can_do": True,
            "rows": body["routine_skips"][0]["rows"], "tainted": True, "created_at": skip.created_at}]
        assert [(s["id"], s["tainted"]) for s in body["routine_skips"]] == [(skip.id, True)]
        assert (body["count"], body["blocked_count"]) == (0, 1)
        assert (await client.post(f"/api/routine-skips/{skip.id}/dismiss", headers=ORIGIN)).status_code == 200
        assert (await client.get("/api/my-turn")).json()["blocked_count"] == 0


class _RaisingExecutor:
    async def run(self, *args, **kwargs):
        raise RuntimeError("the audit row could not be written")


class _CountingExecutor:
    def __init__(self, inner) -> None:
        self.inner, self.calls = inner, 0

    async def run(self, *args, **kwargs):
        self.calls += 1
        await asyncio.sleep(0)
        return await self.inner.run(*args, **kwargs)


def _service(app, executor) -> RoutineReviewService:
    state = app.state
    return RoutineReviewService(state.routine_review_store, executor, state.events, state.routine_store)


async def test_a_do_whose_executor_raises_ends_failed(cfg, app, caplog):
    user, _, _, skip = await _rig(cfg, app)
    with caplog.at_level(logging.WARNING), pytest.raises(RuntimeError):
        await _service(app, _RaisingExecutor()).do(user.id, skip.id)
    assert (await app.state.routine_review_store.get_skip(user.id, skip.id)).state == "failed"
    assert "RuntimeError" in caplog.text and "audit row" not in caplog.text


async def test_two_do_it_clicks_at_once_run_the_call_once(cfg, app):
    user, _, _, skip = await _rig(cfg, app)
    executor = _CountingExecutor(ApprovedCalls(app.state.turns.domain, Gate(cfg), app.state.talk, EventHub(cfg)))
    service = _service(app, executor)
    results = await asyncio.gather(service.do(user.id, skip.id), service.do(user.id, skip.id),
                                   return_exceptions=True)
    assert executor.calls == 1
    assert sorted(type(r).__name__ for r in results) == ["SkipClosed", "SkipDone"]
    assert await _note_titles(app, user.id) == []


async def test_allow_that_loses_the_race_stores_no_allowance(cfg, app):
    user, _, routine, skip = await _rig(cfg, app)
    service = _service(app, ApprovedCalls(app.state.turns.domain, Gate(cfg), app.state.talk, EventHub(cfg)))
    results = await asyncio.gather(service.do(user.id, skip.id), service.allow_and_do(user.id, skip.id),
                                   return_exceptions=True)
    assert any(isinstance(r, SkipClosed) for r in results)
    assert await app.state.routine_review_store.live_allowances(user.id, routine.id) == ()


async def test_skips_by_ids_and_routine_names_read_only_this_users(cfg, app):
    user, _, routine, skip = await _rig(cfg, app)
    bob = await register_user(cfg, "bob", PASSWORD)
    service = app.state.routine_review
    assert [s.id for s in await service.by_ids(user.id, (skip.id, "nope", skip.id))] == [skip.id]
    assert await service.by_ids(bob.id, (skip.id,)) == ()
    assert await service.routine_names(user.id, (skip,)) == {routine.id: "Morning tidy"}
    assert await service.routine_names(bob.id, (skip,)) == {routine.id: ""}
    assert await service.by_ids(user.id, ()) == () and await service.routine_names(user.id, ()) == {}
