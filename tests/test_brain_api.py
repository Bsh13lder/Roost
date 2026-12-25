"""The Bot brain hub's routes: every memory and decision across bots, each with its bot's name, and the question
book's rows naming their bot. Another user's bot id is 404; nothing of another user's ever shows."""

from __future__ import annotations

import httpx
import pytest

from roost.brain.constants import BRAIN_PAGE_MAX
from roost.choices.decisions import DecisionBook
from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from team_helpers import make_bot, wait_idle

O = {"Origin": "http://127.0.0.1:18800"}
PASSWORD = "pw-123456"


async def _login(app, cfg, username):
    user = await register_user(cfg, username, PASSWORD)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test")
    assert (await client.post("/api/auth/login", json={"username": username, "password": PASSWORD},
                              headers=O)).status_code == 200
    return client, user.id


@pytest.fixture
async def rig():
    cfg = load_config()
    await init_db(cfg)
    app = create_app(cfg)
    alice, alice_id = await _login(app, cfg, "alice")
    bob, bob_id = await _login(app, cfg, "bob")
    scout = await make_bot(cfg, alice_id, "Scout")
    quill = await make_bot(cfg, alice_id, "Quill")
    yield cfg, app, alice, alice_id, bob, bob_id, scout, quill
    await wait_idle(app.state.turns, timeout=8)
    await alice.aclose()
    await bob.aclose()


async def _add(client, text, kind="fact", bot=None):
    body = {"text": text, "kind": kind, **({"bot_id": bot.id} if bot else {})}
    response = await client.post("/api/memories", json=body, headers=O)
    assert response.status_code == 201
    return response.json()


async def test_every_memory_once_with_its_bots_name(rig):
    cfg, app, alice, uid, bob, bob_id, scout, quill = rig
    await _add(alice, "Ana likes orchids", "about_you")
    await _add(alice, "Short answers", "preference", scout)
    await _add(alice, "Quill writes in Spanish", "fact", quill)
    body = (await alice.get("/api/brain/memories")).json()
    rows = body["memories"]
    assert sorted(r["text"] for r in rows) == ["Ana likes orchids", "Quill writes in Spanish", "Short answers"]
    names = {r["text"]: r["bot_name"] for r in rows}
    assert names == {"Ana likes orchids": None, "Short answers": "Scout", "Quill writes in Spanish": "Quill"}
    assert body["total"] == 3 and body["offset"] == 0
    assert {"id", "bot_id", "bot_name", "kind", "text", "pinned", "tainted", "updated_at"} <= set(rows[0])


async def test_filters_by_bot_kind_and_words(rig):
    cfg, app, alice, uid, bob, bob_id, scout, quill = rig
    await _add(alice, "Ana likes orchids", "about_you")
    await _add(alice, "Short answers", "preference", scout)
    await _add(alice, "Scout checks Orchid prices", "fact", scout)
    await _add(alice, "Quill writes in Spanish", "fact", quill)
    only_scout = (await alice.get("/api/brain/memories", params={"bot_id": scout.id})).json()["memories"]
    assert sorted(r["text"] for r in only_scout) == ["Scout checks Orchid prices", "Short answers"]
    facts = (await alice.get("/api/brain/memories", params={"kind": "fact"})).json()["memories"]
    assert sorted(r["text"] for r in facts) == ["Quill writes in Spanish", "Scout checks Orchid prices"]
    found = (await alice.get("/api/brain/memories", params={"q": "  orchid "})).json()
    assert sorted(r["text"] for r in found["memories"]) == ["Ana likes orchids", "Scout checks Orchid prices"]
    assert found["total"] == 2
    about = (await alice.get("/api/brain/memories", params={"kind": "about_you"})).json()["memories"]
    assert [r["text"] for r in about] == ["Ana likes orchids"]


async def test_pages_with_limit_and_offset(rig):
    cfg, app, alice, uid, bob, bob_id, scout, quill = rig
    for n in range(5):
        await _add(alice, f"Fact number {n}", "fact", scout)
    first = (await alice.get("/api/brain/memories", params={"limit": 2})).json()
    second = (await alice.get("/api/brain/memories", params={"limit": 2, "offset": 2})).json()
    assert (len(first["memories"]), first["total"], first["limit"]) == (2, 5, 2)
    assert {r["id"] for r in first["memories"]}.isdisjoint({r["id"] for r in second["memories"]})
    assert (await alice.get("/api/brain/memories", params={"limit": BRAIN_PAGE_MAX + 1})).status_code == 422
    assert (await alice.get("/api/brain/memories", params={"offset": -1})).status_code == 422
    assert (await alice.get("/api/brain/memories", params={"kind": "secret"})).status_code == 422


async def test_another_users_bot_or_memories_never_show(rig):
    cfg, app, alice, uid, bob, bob_id, scout, quill = rig
    await _add(alice, "Ana likes orchids", "about_you")
    await _add(alice, "Short answers", "preference", scout)
    assert (await bob.get("/api/brain/memories")).json()["memories"] == []
    assert (await bob.get("/api/brain/memories", params={"bot_id": scout.id})).status_code == 404
    assert (await bob.get("/api/brain/decisions", params={"bot_id": scout.id})).status_code == 404
    assert (await bob.get("/api/brain/decisions")).json() == {"decisions": []}


async def test_decisions_across_bots_and_forget(rig):
    cfg, app, alice, uid, bob, bob_id, scout, quill = rig
    book = DecisionBook(app.state.memories)
    first = await book.record(uid, scout.id, "Daily or weekly?", "Weekly", tainted=False)
    await book.record(uid, quill.id, "Which tone?", "Warm", tainted=True)
    await _add(alice, "Not a decision", "fact", scout)
    rows = (await alice.get("/api/brain/decisions")).json()["decisions"]
    assert {(r["bot_name"], r["question"], r["answer"]) for r in rows} == {
        ("Scout", "Daily or weekly?", "Weekly"), ("Quill", "Which tone?", "Warm")}
    assert set(rows[0]) == {"id", "bot_id", "bot_name", "question", "answer", "decided_at", "tainted"}
    only_quill = (await alice.get("/api/brain/decisions", params={"bot_id": quill.id})).json()["decisions"]
    assert [(r["question"], r["tainted"]) for r in only_quill] == [("Which tone?", True)]
    assert (await alice.delete(f"/api/memories/{first.memory_id}", headers=O)).status_code == 204
    left = (await alice.get("/api/brain/decisions")).json()["decisions"]
    assert [r["question"] for r in left] == ["Which tone?"]


async def test_questions_name_their_bot(rig):
    cfg, app, alice, uid, bob, bob_id, scout, quill = rig
    thread, _ = await app.state.talk.ensure_main_thread(uid, scout.id)
    question = await app.state.questions.note(uid, scout.id, thread.id, "Daily or weekly?", "weekly", None,
                                              routine_id=None, tainted=False)
    rows = (await alice.get("/api/questions")).json()["questions"]
    assert [(r["id"], r["bot_name"]) for r in rows] == [(question.id, "Scout")]
    dismissed = await alice.post(f"/api/questions/{question.id}/dismiss", headers=O)
    assert dismissed.json()["bot_name"] == "Scout"
    assert (await bob.get("/api/questions", params={"bot_id": scout.id})).status_code == 404
