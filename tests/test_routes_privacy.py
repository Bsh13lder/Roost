"""Private names over HTTP (Task 6): the list, the find-names switch with its one download, and What was hidden."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.privacy.constants import NAME_FINDER_FILES, NAME_MAX_CHARS, PRIVATE_NAMES_MAX
from roost.privacy.addresses import find_addresses
from roost.privacy.mask import build_mask
from roost.privacy.model_files import ModelDownloadError, NameModelDownload
from roost.privacy.names import ListedName, find_listed
from team_helpers import make_bot

O = {"Origin": "http://127.0.0.1:18800"}
NAMES = "/api/privacy/names"
SETTINGS = "/api/privacy/settings"


async def _login(app, username: str) -> httpx.AsyncClient:
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test")
    await client.post("/api/auth/login", json={"username": username, "password": "pw-123456"}, headers=O)
    return client


@pytest.fixture
async def rig(tmp_path):
    cfg = load_config()
    await init_db(cfg)
    app = create_app()
    await register_user(cfg, "alice", "pw-123456")
    await register_user(cfg, "bob", "pw-123456")
    alice, bob = await _login(app, "alice"), await _login(app, "bob")
    yield app, cfg, alice, bob
    await alice.aclose()
    await bob.aclose()


async def test_add_list_edit_delete_and_cross_user_404(rig):
    _, _, alice, bob = rig
    made = await alice.post(NAMES, json={"kind": "person", "name": "María García", "variants": ["Mari"]}, headers=O)
    assert made.status_code == 201
    row = made.json()
    assert (row["kind"], row["name"], row["variants"]) == ("person", "María García", ["Mari"])
    assert (await alice.get(NAMES)).json() == [row]
    assert (await bob.get(NAMES)).json() == []
    edited = await alice.patch(f"{NAMES}/{row['id']}", json={"name": "María G.", "kind": "business"}, headers=O)
    assert edited.status_code == 200 and (edited.json()["name"], edited.json()["kind"]) == ("María G.", "business")
    assert (await bob.patch(f"{NAMES}/{row['id']}", json={"name": "x"}, headers=O)).status_code == 404
    assert (await bob.delete(f"{NAMES}/{row['id']}", headers=O)).status_code == 404
    assert (await alice.get(NAMES)).json()[0]["name"] == "María G."
    assert (await alice.delete(f"{NAMES}/{row['id']}", headers=O)).status_code == 204
    assert (await alice.get(NAMES)).json() == []


async def test_conflicts_and_bad_bodies(rig):
    _, _, alice, _ = rig
    assert (await alice.post(NAMES, json={"kind": "person", "name": "Ana"}, headers=O)).status_code == 201
    assert (await alice.post(NAMES, json={"kind": "person", "name": "ANA"}, headers=O)).status_code == 409
    other = (await alice.post(NAMES, json={"kind": "person", "name": "Eva"}, headers=O)).json()
    assert (await alice.patch(f"{NAMES}/{other['id']}", json={"name": "ana"}, headers=O)).status_code == 409
    for body in ({"kind": "person", "name": " "}, {"kind": "person", "name": "x" * (NAME_MAX_CHARS + 1)},
                 {"kind": "address", "name": "Calle 1"}, {"kind": "person", "name": "Z", "variants": [""]},
                 {"kind": "person"}, {"kind": "person", "name": "Z", "extra": 1}):
        assert (await alice.post(NAMES, json=body, headers=O)).status_code == 422, body
    assert (await alice.patch(f"{NAMES}/{other['id']}", json={"kind": "address"}, headers=O)).status_code == 422
    assert (await alice.post(NAMES, json={"kind": "person", "name": "Q"})).status_code == 403   # no Origin


async def test_a_full_list_is_a_409(rig):
    _, _, alice, _ = rig
    for number in range(PRIVATE_NAMES_MAX):
        assert (await alice.post(NAMES, json={"kind": "person", "name": f"Name {number}"}, headers=O)).status_code == 201
    assert (await alice.post(NAMES, json={"kind": "person", "name": "One more"}, headers=O)).status_code == 409


async def test_settings_state_machine_with_one_fake_download(rig, tmp_path):
    app, _, alice, bob = rig
    release, calls = asyncio.Event(), []

    async def slow(models_dir):
        calls.append(models_dir)
        await release.wait()
        models_dir.mkdir(parents=True, exist_ok=True)
        for name, _, _ in NAME_FINDER_FILES:
            (models_dir / name).write_bytes(b"x")

    app.state.name_model = NameModelDownload(tmp_path / "models", slow)
    assert (await alice.get(SETTINGS)).json() == {"find_names": False, "model": "missing"}
    first = await alice.put(SETTINGS, json={"find_names": True}, headers=O)
    assert first.json() == {"find_names": True, "model": "downloading"}
    await asyncio.sleep(0)
    await alice.put(SETTINGS, json={"find_names": True}, headers=O)   # a second PUT starts nothing
    assert (await bob.get(SETTINGS)).json() == {"find_names": False, "model": "downloading"}   # the model is shared
    release.set()
    await app.state.name_model._task
    assert len(calls) == 1
    assert (await alice.get(SETTINGS)).json() == {"find_names": True, "model": "ready"}
    off = await alice.put(SETTINGS, json={"find_names": False}, headers=O)
    assert off.json() == {"find_names": False, "model": "ready"}   # off keeps the files
    assert (await alice.put(SETTINGS, json={"find_names": "yes"}, headers=O)).status_code == 422


@pytest.mark.parametrize("error", [ModelDownloadError("bad"), OSError(28, "No space left")])
async def test_a_failed_download_shows_failed_keeps_the_switch_and_retries(rig, tmp_path, error):
    app, _, alice, _ = rig
    attempts = []

    async def broken(models_dir):
        attempts.append(1)
        raise error

    app.state.name_model = NameModelDownload(tmp_path / "models", broken)
    await alice.put(SETTINGS, json={"find_names": True}, headers=O)
    await app.state.name_model._task
    assert (await alice.get(SETTINGS)).json() == {"find_names": True, "model": "failed"}
    await alice.put(SETTINGS, json={"find_names": True}, headers=O)   # retried
    await app.state.name_model._task
    assert len(attempts) == 2


async def test_files_already_there_are_ready_and_no_download_starts(rig, tmp_path):
    app, _, alice, _ = rig
    models = tmp_path / "models"
    models.mkdir()
    for name, _, _ in NAME_FINDER_FILES:
        (models / name).write_bytes(b"x")

    async def never(models_dir):
        raise AssertionError("must not download")

    app.state.name_model = NameModelDownload(models, never)
    assert (await alice.put(SETTINGS, json={"find_names": True}, headers=O)).json() == {"find_names": True,
                                                                                         "model": "ready"}


async def test_what_was_hidden_lists_only_what_is_hidden_now(rig):
    """Final review, Important 1: a name only the old finder guessed is not hidden any more, so it is not listed;
    listed names and street addresses are."""
    app, cfg, alice, bob = rig
    user_id = (await alice.get("/api/auth/me")).json()["id"]
    bot = await make_bot(cfg, user_id, "Gela")
    thread = (await alice.post(f"/api/bots/{bot.id}/chat", headers=O)).json()["id"]
    await alice.post(NAMES, json={"kind": "person", "name": "Ana Ruiz", "variants": ["Anita"]}, headers=O)
    entries = (ListedName("n", "person", "Ana Ruiz", ()), ListedName("m", "person", "Beto Gil", ()))
    mask = build_mask(["Ana Ruiz wrote to Beto Gil from ana@example.com at Calle Mayor 12"],
                      extra=(lambda text: find_listed(text, entries), find_addresses))
    await app.state.private_names.save_map(user_id, thread, mask)
    rows = (await alice.get(f"/api/threads/{thread}/hidden")).json()
    assert {(r["kind"], r["value"], r["listed"]) for r in rows} == {("person", "Ana Ruiz", True),
                                                                    ("address", "Calle Mayor 12", False)}
    assert all(set(r) == {"placeholder", "kind", "value", "listed"} for r in rows)
    assert "example.com" not in str(rows)
    assert (await bob.get(f"/api/threads/{thread}/hidden")).status_code == 404
    assert (await alice.get("/api/threads/nope/hidden")).status_code == 404
