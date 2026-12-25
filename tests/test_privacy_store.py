"""Private names (docs/plans/2026-12-04-roost-private-names-design.md): the list, each chat's placeholder map and the
find-names switch are sealed, per user, and a map keeps its numbers."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace

import pytest

from roost.config import load_config
from roost.crypto.encryption import encrypt_field, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session, get_db_path, init_db
from roost.db.migrations import latest_version
from roost.gateway.auth import register_user
from roost.privacy.constants import NAME_MAX_CHARS, NAME_VARIANTS_MAX, PRIVATE_NAMES_MAX
from roost.privacy.addresses import find_addresses
from roost.privacy.mask import build_mask, hide
from roost.privacy.names import ListedName, find_listed
from roost.privacy.store import NameExists, NameInvalid, NameNotFound, NamesFull, PrivateNameStore


@pytest.fixture
async def rig():
    cfg = load_config()
    await init_db(cfg)
    alice = await register_user(cfg, "alice", "pw-123456")
    bob = await register_user(cfg, "bob", "pw-123456")
    return cfg, PrivateNameStore(cfg), alice.id, bob.id


async def _thread(cfg, user_id: str, thread_id: str = "t1") -> str:
    async with db_session(cfg) as db:
        await db.execute("PRAGMA foreign_keys = OFF")        # a bare thread row is enough here
        cols = [r[1] for r in await (await db.execute("PRAGMA table_info(threads)")).fetchall()]
        values = {"id": thread_id, "user_id": user_id, "bot_id": "b1", "created_at": "2026-12-05T00:00:00+00:00",
                  "updated_at": "2026-12-05T00:00:00+00:00"}
        use = [c for c in cols if c in values]
        await db.execute(f"INSERT INTO threads ({', '.join(use)}) VALUES ({', '.join('?' for _ in use)})",
                         tuple(values[c] for c in use))
        await db.commit()
    return thread_id


def _raw(cfg, table: str) -> str:
    with sqlite3.connect(get_db_path(cfg)) as db:
        return repr(db.execute(f"SELECT * FROM {table}").fetchall())


def _ana():
    names = (ListedName("n", "person", "Ana", ()),)
    return lambda text: find_listed(text, names)


async def test_add_list_update_delete_round_trip(rig):
    _, store, alice, _ = rig
    added = await store.add(alice, "person", "María García", ("Mari",))
    assert (added.kind, added.name, added.variants) == ("person", "María García", ("Mari",))
    assert await store.list(alice) == (added,)
    changed = await store.update(alice, added.id, name="María G.", variants=("Mari", "Maria"), kind="business")
    assert (changed.name, changed.variants, changed.kind) == ("María G.", ("Mari", "Maria"), "business")
    assert (await store.list(alice))[0] == changed
    await store.delete(alice, added.id)
    assert await store.list(alice) == ()


async def test_values_are_sealed_in_the_database(rig):
    cfg, store, alice, _ = rig
    await store.add(alice, "person", "María García", ("Mari",))
    raw = _raw(cfg, "private_names")
    assert "María" not in raw and "Mari" not in raw and "enc:v2:" in raw


async def test_the_same_name_in_another_case_exists(rig):
    _, store, alice, bob = rig
    await store.add(alice, "person", "María García", ())
    with pytest.raises(NameExists):
        await store.add(alice, "business", "maria garcia", ())
    await store.add(bob, "person", "María García", ())      # another user may list it


async def test_renaming_onto_another_listed_name_exists(rig):
    _, store, alice, _ = rig
    await store.add(alice, "person", "Ana", ())
    other = await store.add(alice, "person", "Luis", ())
    with pytest.raises(NameExists):
        await store.update(alice, other.id, name="ANA")


async def test_another_users_name_is_not_found(rig):
    _, store, alice, bob = rig
    added = await store.add(alice, "person", "Ana", ())
    with pytest.raises(NameNotFound):
        await store.update(bob, added.id, name="Hacked")
    with pytest.raises(NameNotFound):
        await store.delete(bob, added.id)
    assert (await store.list(alice))[0].name == "Ana"
    assert await store.list(bob) == ()


async def test_inputs_are_checked(rig):
    _, store, alice, _ = rig
    too_many = tuple(f"v{i}" for i in range(NAME_VARIANTS_MAX + 1))
    for kind, name, variants in (("address", "Calle 1", ()), ("person", "  ", ()),
                                 ("person", "x" * (NAME_MAX_CHARS + 1), ()), ("person", "Ana", too_many),
                                 ("person", "Ana", ("",))):
        with pytest.raises(NameInvalid):
            await store.add(alice, kind, name, variants)


async def test_the_list_is_capped(rig):
    _, store, alice, _ = rig
    for i in range(PRIVATE_NAMES_MAX):
        await store.add(alice, "person", f"Name {i}", ())
    with pytest.raises(NamesFull):
        await store.add(alice, "person", "One more", ())


async def test_a_map_round_trip_keeps_numbers_and_is_sealed(rig):
    cfg, store, alice, _ = rig
    thread = await _thread(cfg, alice)
    maria = ListedName("n1", "person", "María García", ())
    luis = ListedName("n2", "person", "Luis", ())
    first = build_mask(["write to maria garcia at ana@example.com"], extra=(lambda t: find_listed(t, (maria,)),))
    await store.save_map(alice, thread, first)
    raw = _raw(cfg, "privacy_maps").lower()
    assert "maria" not in raw and "example" not in raw
    loaded = await store.thread_map(alice, thread)
    assert dict(loaded.by_placeholder) == {"⟦person 1⟧": "María García"}     # only names are stored, no email
    later = build_mask(["Luis then María García"], extra=(lambda t: find_listed(t, (maria, luis)),), start=loaded)
    assert dict(later.by_placeholder)["⟦person 1⟧"] == "María García"
    assert dict(later.by_placeholder)["⟦person 2⟧"] == "Luis"
    assert "⟦person 1⟧" in hide("ask María García", later)
    await store.save_map(alice, thread, later)
    assert dict((await store.thread_map(alice, thread)).by_placeholder) == dict(later.by_placeholder)


async def test_a_map_keeps_which_names_the_model_found(rig):
    cfg, store, alice, _ = rig
    thread = await _thread(cfg, alice)
    ana = ListedName("x", "person", "Ana Ruiz", ())
    mask = replace(build_mask(["Ana Ruiz"], extra=(lambda t: find_listed(t, (ana,)),)),
                   found=("person:ana ruiz", "email:ana@example.com"))
    await store.save_map(alice, thread, mask)
    assert (await store.thread_map(alice, thread)).found == ("person:ana ruiz",)   # names only, like the map


async def test_a_map_keeps_which_addresses_were_in_your_own_text_and_old_maps_have_none(rig):
    cfg, store, alice, _ = rig
    thread = await _thread(cfg, alice)
    mask = replace(build_mask(["Calle Mayor 12"], extra=(find_addresses,)),
                   own=("address:calle mayor 12", "email:ana@example.com"))
    await store.save_map(alice, thread, mask)
    assert (await store.thread_map(alice, thread)).own == ("address:calle mayor 12",)
    dek = await get_user_dek(cfg, alice)
    old = encrypt_field(json.dumps({"keys": [], "values": [], "found": []}), dek,
                        user_aad(alice, "privacy_maps:map"))
    con = sqlite3.connect(get_db_path(cfg))
    try:
        con.execute("UPDATE privacy_maps SET map = ? WHERE user_id = ?", (old, alice))
        con.commit()
    finally:
        con.close()
    assert (await store.thread_map(alice, thread)).own == ()


async def test_no_map_is_empty_and_another_user_sees_none(rig):
    cfg, store, alice, bob = rig
    thread = await _thread(cfg, alice)
    assert (await store.thread_map(alice, thread)).empty
    await store.save_map(alice, thread, build_mask(["Ana"], extra=(_ana(),)))
    assert not (await store.thread_map(alice, thread)).empty
    assert (await store.thread_map(bob, thread)).empty
    with pytest.raises(NameNotFound):
        await store.save_map(bob, thread, build_mask(["Ana"], extra=(_ana(),)))


async def test_find_names_is_off_until_set(rig):
    _, store, alice, bob = rig
    assert await store.find_names(alice) is False
    await store.set_find_names(alice, True)
    assert await store.find_names(alice) is True and await store.find_names(bob) is False
    await store.set_find_names(alice, False)
    assert await store.find_names(alice) is False


async def test_migration_55_is_additive(rig):
    cfg, *_ = rig
    assert latest_version() >= 55
    with sqlite3.connect(get_db_path(cfg)) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"private_names", "privacy_maps", "privacy_settings", "users", "threads"} <= tables


async def test_a_stored_map_drops_a_web_address_the_model_once_found(rig):
    """Maps saved before the web-address rule may hold one (``⟦address 2⟧`` = https://web.whatsapp.com): it is
    read back as nothing, so it is neither hidden from the model nor private to a page."""
    cfg, store, alice, _ = rig
    thread = await _thread(cfg, alice)
    dek = await get_user_dek(cfg, alice)
    payload = {"keys": [["address:https://web.whatsapp.com", "⟦address 2⟧"], ["person:ana ruiz", "⟦person 1⟧"]],
               "values": [["⟦address 2⟧", "https://web.whatsapp.com"], ["⟦person 1⟧", "Ana Ruiz"]],
               "found": ["address:https://web.whatsapp.com", "person:ana ruiz"],
               "own": ["address:https://web.whatsapp.com"]}
    await store.save_map(alice, thread, build_mask(["Ana"], extra=(_ana(),)))
    sealed = encrypt_field(json.dumps(payload), dek, user_aad(alice, "privacy_maps:map"))
    con = sqlite3.connect(get_db_path(cfg))
    try:
        con.execute("UPDATE privacy_maps SET map = ? WHERE user_id = ?", (sealed, alice))
        con.commit()
    finally:
        con.close()
    loaded = await store.thread_map(alice, thread)
    assert dict(loaded.by_placeholder) == {"⟦person 1⟧": "Ana Ruiz"}
    assert dict(loaded.by_key) == {"person:ana ruiz": "⟦person 1⟧"}
    assert loaded.found == ("person:ana ruiz",) and loaded.own == ()
    assert hide("open https://web.whatsapp.com", loaded) == "open https://web.whatsapp.com"
