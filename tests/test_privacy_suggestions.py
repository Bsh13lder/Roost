"""Name suggestions and notes (docs/plans/2026-12-19-roost-names-you-choose, Task 1)."""

from __future__ import annotations

import httpx
import pytest

from roost.config import load_config
from roost.db.connection import db_session, init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.privacy.constants import NAME_NOTE_MAX_CHARS, NAME_SUGGESTIONS_MAX
from roost.privacy.mask import Mask
from roost.privacy.store import NameInvalid, NameNotFound, PrivateNameStore
from roost.privacy.suggestions import SuggestionStore
from test_privacy_store import _thread

ORIGIN = {"Origin": "http://127.0.0.1:18800"}


@pytest.fixture
async def rig():
    cfg = load_config()
    await init_db(cfg)
    alice = await register_user(cfg, "alice", "pw-123456")
    bob = await register_user(cfg, "bob", "pw-123456")
    names = PrivateNameStore(cfg)
    return cfg, names, SuggestionStore(names), alice.id, bob.id


async def test_dedupes_by_folded_key_and_counts_seen(rig):
    _, _, sug, a, _ = rig
    await sug.suggest(a, [("person", "José Ruiz"), ("person", "jose ruiz"), ("person", "José Ruiz")])
    rows = await sug.suggestions(a)
    assert len(rows) == 1 and rows[0].seen == 3 and rows[0].name == "José Ruiz"


async def test_only_people_and_sane_lengths(rig):
    _, _, sug, a, _ = rig
    await sug.suggest(a, [("business", "Acme"), ("address", "Calle del Pez 7"), ("person", "A"), ("person", "x" * 81)])
    assert await sug.suggestions(a) == ()


async def test_skips_listed_any_spelling_and_dismissed(rig):
    _, names, sug, a, _ = rig
    await names.add(a, "person", "Marta Quintero", ("Marti",))
    await sug.suggest(a, [("person", "marta quintero"), ("person", "MARTI"), ("person", "Luis Gil")])
    [only] = await sug.suggestions(a)
    await sug.dismiss_suggestion(a, only.id)
    await sug.suggest(a, [("person", "Luis Gil")])
    assert await sug.suggestions(a) == ()


async def test_caps_at_max_dropping_oldest(rig):
    _, _, sug, a, _ = rig
    await sug.suggest(a, [("person", f"Person {chr(65 + i // 26)}{chr(65 + i % 26)}") for i in range(NAME_SUGGESTIONS_MAX + 3)])
    rows = await sug.suggestions(a)
    assert len(rows) == NAME_SUGGESTIONS_MAX
    assert "Person AA" not in {r.name for r in rows}


async def test_hide_moves_to_list_with_note_and_other_user_404(rig):
    _, names, sug, a, b = rig
    await sug.suggest(a, [("person", "Luis Gil")])
    [item] = await sug.suggestions(a)
    with pytest.raises(NameNotFound):
        await sug.hide_suggestion(b, item.id)
    with pytest.raises(NameNotFound):
        await sug.dismiss_suggestion(b, item.id)
    made = await sug.hide_suggestion(a, item.id, "  my   dentist ")
    assert made.note == "my dentist" and made.kind == "person"
    assert [n.name for n in await names.list(a)] == ["Luis Gil"]
    assert (await names.list(a))[0].note == "my dentist"
    assert await sug.suggestions(a) == ()


async def test_a_name_listed_later_leaves_the_suggestions(rig):
    _, names, sug, a, _ = rig
    await sug.suggest(a, [("person", "Luis Gil"), ("person", "Eva Sanz")])
    await names.add(a, "person", "luis gil")
    await names.add(a, "person", "Eva Maria", ("eva sanz",))
    assert await sug.suggestions(a) == ()


async def test_hide_when_already_listed_returns_the_listed_name_and_drops_the_row(rig):
    _, names, sug, a, _ = rig
    await sug.suggest(a, [("person", "Luis Gil")])
    [item] = await sug.suggestions(a)
    listed = await names.add(a, "person", "luis gil")
    made = await sug.hide_suggestion(a, item.id)
    assert made == listed
    assert [n.name for n in await names.list(a)] == ["luis gil"]
    with pytest.raises(NameNotFound):
        await sug.dismiss_suggestion(a, item.id)


async def test_note_limit_and_update(rig):
    _, names, _, a, _ = rig
    with pytest.raises(NameInvalid):
        await names.add(a, "person", "Ana", note="x" * (NAME_NOTE_MAX_CHARS + 1))
    made = await names.add(a, "person", "Ana", note="friend")
    kept = await names.update(a, made.id, variants=("Anita",))
    assert kept.note == "friend"
    assert (await names.update(a, made.id, note="")).note == ""


async def test_seed_copies_found_persons_once(rig):
    cfg, names, sug, a, _ = rig
    await _thread(cfg, a)
    mask = Mask((("person:marta quintero", "⟦person 1⟧"), ("address:calle del pez 7", "⟦address 1⟧")),
                (("⟦person 1⟧", "Marta Quintero"), ("⟦address 1⟧", "Calle del Pez 7")),
                ("person:marta quintero", "address:calle del pez 7"))
    await names.save_map(a, "t1", mask)
    assert await sug.seed_from_maps(a) == 1
    assert [s.name for s in await sug.suggestions(a)] == ["Marta Quintero"]
    [item] = await sug.suggestions(a)
    await sug.dismiss_suggestion(a, item.id)
    assert await sug.seed_from_maps(a) == 0
    assert await sug.suggestions(a) == ()
    async with db_session(cfg) as db:
        row = await (await db.execute("SELECT suggestions_seeded FROM privacy_settings WHERE user_id = ?", (a,))).fetchone()
    assert row[0] == 1


async def test_seed_goes_on_past_a_map_that_does_not_open(rig, caplog):
    cfg, names, sug, a, _ = rig
    await _thread(cfg, a)
    await names.save_map(a, "t1", Mask((("person:luis gil", "⟦person 1⟧"),), (("⟦person 1⟧", "Luis Gil"),),
                                       ("person:luis gil",)))
    await _thread(cfg, a, "broken")
    async with db_session(cfg) as db:
        await db.execute("INSERT INTO privacy_maps (user_id, thread_id, map, updated_at) "
                         "SELECT user_id, 'broken', 'enc:v2:not-real', updated_at FROM privacy_maps WHERE user_id = ?",
                         (a,))
        await db.commit()
    assert await sug.seed_from_maps(a) == 1
    assert [s.name for s in await sug.suggestions(a)] == ["Luis Gil"]
    mine = [r.getMessage() for r in caplog.records if r.name == "roost.privacy.suggestions"]
    assert mine and all("not-real" not in line for line in mine)
    async with db_session(cfg) as db:
        row = await (await db.execute("SELECT suggestions_seeded FROM privacy_settings WHERE user_id = ?", (a,))).fetchone()
    assert row[0] == 1


async def test_seed_sets_flag_with_no_maps(rig):
    _, _, sug, a, _ = rig
    assert await sug.seed_from_maps(a) == 0
    assert await sug.seed_from_maps(a) == 0


async def test_routes(rig):
    cfg, names, sug, a, b = rig
    app = create_app()
    async def login(u):
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test")
        await c.post("/api/auth/login", json={"username": u, "password": "pw-123456"}, headers=ORIGIN)
        return c
    alice, bob = await login("alice"), await login("bob")
    await sug.suggest(a, [("person", "Luis Gil"), ("person", "Eva Mora")])
    got = (await alice.get("/api/privacy/suggestions")).json()
    assert {g["name"] for g in got} == {"Luis Gil", "Eva Mora"} and set(got[0]) == {"id", "name", "seen"}
    luis = next(g for g in got if g["name"] == "Luis Gil")["id"]
    eva = next(g for g in got if g["name"] == "Eva Mora")["id"]
    assert (await bob.post(f"/api/privacy/suggestions/{luis}/hide", json={}, headers=ORIGIN)).status_code == 404
    assert (await bob.post(f"/api/privacy/suggestions/{luis}/dismiss", headers=ORIGIN)).status_code == 404
    bad = await alice.post(f"/api/privacy/suggestions/{luis}/hide", json={"note": "x" * 41}, headers=ORIGIN)
    assert bad.status_code == 422
    ok = await alice.post(f"/api/privacy/suggestions/{luis}/hide", json={"note": "dentist"}, headers=ORIGIN)
    assert ok.status_code == 200 and ok.json()["note"] == "dentist" and ok.json()["name"] == "Luis Gil"
    assert (await alice.post(f"/api/privacy/suggestions/{eva}/dismiss", headers=ORIGIN)).status_code == 204
    assert (await alice.post(f"/api/privacy/suggestions/{eva}/dismiss", headers=ORIGIN)).status_code == 404
    assert (await alice.get("/api/privacy/suggestions")).json() == []
    added = await alice.post("/api/privacy/names", json={"kind": "person", "name": "Ana", "note": "x" * 41}, headers=ORIGIN)
    assert added.status_code == 422
    added = await alice.post("/api/privacy/names", json={"kind": "person", "name": "Ana", "note": "pal"}, headers=ORIGIN)
    assert added.json()["note"] == "pal"
    await alice.aclose()
    await bob.aclose()
