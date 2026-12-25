"""Privacy P4 (owner, 2026-11-14): a bot's Private mode. Its runs send no memories and only the last few messages,
and nothing after a run (memory capture, the chat summary) asks a model about the chat."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.config import load_config
from roost.db.connection import init_db
from roost.db.migrations import latest_version
from roost.desk import DeskFactory
from roost.events.hub import EventHub
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.llm.scripted import ScriptedModel
from roost.llm.types import TextDelta, TurnDone
from roost.memory.hooks import MemoryHooks
from roost.memory.models import MemoryDraft
from roost.privacy.constants import PRIVATE_HISTORY_MESSAGES, PRIVATE_MEMORY_TEXT
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from team_helpers import RecordingModel, make_bot, send, wait_idle

O = {"Origin": "http://127.0.0.1:18800"}


class CountingWorker:
    def __init__(self):
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        yield TextDelta("[]")
        yield TurnDone("end_turn")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@pytest.fixture
async def user_id(cfg):
    return (await register_user(cfg, "alice", "pw-123456")).id


def test_schema_49_adds_private_mode():
    assert latest_version() >= 49


def test_the_switch_is_a_route_off_by_default_and_another_users_bot_is_404():
    c = TestClient(create_app())
    assert c.post("/api/auth/register", json={"username": "alice", "password": "pw-123456"}, headers=O).status_code == 201
    [main] = c.get("/api/bots").json()
    assert main["private_mode"] is False
    on = c.put(f"/api/bots/{main['id']}/private-mode", json={"on": True}, headers=O)
    assert on.status_code == 200 and on.json()["private_mode"] is True
    assert c.get("/api/bots").json()[0]["private_mode"] is True
    assert c.put(f"/api/bots/{main['id']}/private-mode", json={"on": "yes"}, headers=O).status_code == 422
    assert c.put("/api/bots/nope/private-mode", json={"on": True}, headers=O).status_code == 404


async def _private_run(cfg, user_id, worker, earlier: int = 0):
    bots, talk, events = BotStore(cfg), TalkStore(cfg), EventHub(cfg)
    hooks = MemoryHooks(cfg, talk, events, worker=worker)
    bot = await make_bot(cfg, user_id, "Scout")
    await hooks.service.save(user_id, MemoryDraft(kind="fact", text="Ana likes orchids", bot_id=bot.id,
                                                  source="user", created_by_bot=None))
    assert (await bots.set_private_mode(user_id, bot.id, True)).private_mode is True
    model = RecordingModel(ScriptedModel())
    runner = TurnRunner(cfg, bots, talk, events, DeskFactory(cfg), model, ActivityBoard(), memory=hooks)
    thread = await talk.create_thread(user_id, bot.id)
    for n in range(earlier):
        await talk.add_message(user_id, thread.id, "user", f"earlier message {n}")
    long_text = "My sister Ana's birthday is on 12 May and she loves orchids, please keep that in mind."
    await send(type("R", (), {"talk": talk, "runner": runner})(), user_id, bot.id, thread.id, long_text)
    await wait_idle(runner)
    return model


async def test_a_private_bot_sends_no_memories_and_nothing_is_captured(cfg, user_id):
    worker = CountingWorker()
    model = await _private_run(cfg, user_id, worker)
    system = model.requests[0].system
    assert "Ana likes orchids" not in system and PRIVATE_MEMORY_TEXT in system
    assert worker.calls == 0          # no memory capture, no chat summary


async def test_a_private_bot_sends_only_the_last_few_messages(cfg, user_id):
    model = await _private_run(cfg, user_id, CountingWorker(), earlier=PRIVATE_HISTORY_MESSAGES + 10)
    turns = model.requests[0].turns
    assert len(turns) <= PRIVATE_HISTORY_MESSAGES
    assert "earlier message 0" not in "".join(turn.text for turn in turns)
