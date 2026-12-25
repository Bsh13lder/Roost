"""Private names, final review fix 7: every model call pays the privacy pass, so the plan and the hiding run in a
worker thread, and the listed names and the Find names switch are kept for a few seconds per user (forgotten at once
when the privacy routes change them)."""

from __future__ import annotations

import threading
from typing import AsyncIterator

import httpx
import pytest

from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.llm.types import ChatTurn, ModelEvent, ModelRequest, PrivacyScope, TurnDone
from roost.privacy import model as model_mod
from roost.privacy import sources as privacy_sources
from roost.privacy.constants import PRIVACY_SOURCES_CACHE_S
from roost.privacy.mask import Mask
from roost.privacy.model import PrivateModel
from roost.privacy.names import ListedName
from roost.privacy.store import PrivateNameStore

ANA = ListedName("n1", "person", "Ana García", ())
ORIGIN = {"Origin": "http://127.0.0.1:18800"}


class Store:
    def __init__(self) -> None:
        self.lists = 0
        self.switch_reads = 0
        self.listed: tuple[ListedName, ...] = (ANA,)

    async def list(self, user_id: str) -> tuple[ListedName, ...]:
        self.lists += 1
        return self.listed

    async def thread_map(self, user_id: str, thread_id: str) -> Mask:
        return Mask()

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None:
        return None

    async def find_names(self, user_id: str) -> bool:
        self.switch_reads += 1
        return True


async def test_names_and_the_switch_are_kept_for_a_few_seconds_per_user(monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(privacy_sources, "_monotonic", lambda: clock["now"])
    store = Store()
    sources = privacy_sources.StorePrivacySources(store, finder_mode="fake")
    assert await sources.names("u") == (ANA,) and await sources.names("u") == (ANA,)
    assert await sources.detector("u") is not None and await sources.detector("u") is not None
    assert (store.lists, store.switch_reads) == (1, 1)
    await sources.names("other")
    assert store.lists == 2                                  # per user
    clock["now"] += PRIVACY_SOURCES_CACHE_S + 0.1
    await sources.names("u")
    await sources.detector("u")
    assert (store.lists, store.switch_reads) == (3, 2)       # stale: read again
    sources.forget("u")
    await sources.names("u")
    await sources.detector("u")
    assert (store.lists, store.switch_reads) == (4, 3)       # forgotten: read again at once
    assert 0 < PRIVACY_SOURCES_CACHE_S <= 10


async def test_a_failed_read_is_not_kept():
    class Flaky(Store):
        async def list(self, user_id: str) -> tuple[ListedName, ...]:
            self.lists += 1
            if self.lists == 1:
                raise RuntimeError("locked")
            return self.listed

    store = Flaky()
    sources = privacy_sources.StorePrivacySources(store)
    with pytest.raises(RuntimeError):
        await sources.names("u")
    assert await sources.names("u") == (ANA,)


async def test_the_privacy_routes_forget_the_kept_names_and_switch(tmp_path):
    cfg = load_config()
    await init_db(cfg)
    app = create_app()
    user = await register_user(cfg, "alice", "pw-123456")
    sources = privacy_sources.StorePrivacySources(PrivateNameStore(cfg), finder_mode="fake")
    privacy_sources.install(sources)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test")
    try:
        await client.post("/api/auth/login", json={"username": "alice", "password": "pw-123456"}, headers=ORIGIN)
        assert await sources.names(user.id) == () and await sources.detector(user.id) is None
        made = (await client.post("/api/privacy/names", json={"kind": "person", "name": "Ana García"},
                                  headers=ORIGIN)).json()
        assert [n.name for n in await sources.names(user.id)] == ["Ana García"]
        await client.patch(f"/api/privacy/names/{made['id']}", json={"name": "Ana G."}, headers=ORIGIN)
        assert [n.name for n in await sources.names(user.id)] == ["Ana G."]
        await client.delete(f"/api/privacy/names/{made['id']}", headers=ORIGIN)
        assert await sources.names(user.id) == ()
        await client.put("/api/privacy/settings", json={"find_names": True}, headers=ORIGIN)
        assert await sources.detector(user.id) is not None
    finally:
        await client.aclose()
        privacy_sources.install(None)


class Recorder:
    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        yield TurnDone("end_turn")


class NoDetector:
    async def names(self, user_id):
        return (ANA,)

    async def thread_map(self, user_id, thread_id):
        return Mask()

    async def save_map(self, user_id, thread_id, mask):
        return None

    async def detector(self, user_id):
        return None


@pytest.mark.parametrize("scope", [PrivacyScope("u1", "t1"), PrivacyScope("u1"), None])
async def test_the_plan_and_the_hiding_run_off_the_event_loop_even_with_no_detector(monkeypatch, scope):
    loop_thread = threading.get_ident()
    seen: dict[str, int] = {}
    real_build, real_hide = model_mod.build_mask, model_mod.hide_request

    def build(*args, **kwargs):
        seen["plan"] = threading.get_ident()
        return real_build(*args, **kwargs)

    def hide(*args, **kwargs):
        seen["hide"] = threading.get_ident()
        return real_hide(*args, **kwargs)

    monkeypatch.setattr(model_mod, "build_mask", build)
    monkeypatch.setattr(model_mod, "hide_request", hide)
    request = ModelRequest(system="s", turns=(ChatTurn("user", "Ana García, ana@mail.com"),), tools=(), model="m",
                           privacy=scope)
    async for _ in PrivateModel(Recorder(), sources=lambda: NoDetector()).stream(request):
        pass
    assert set(seen) == {"plan", "hide"} and loop_thread not in seen.values()
