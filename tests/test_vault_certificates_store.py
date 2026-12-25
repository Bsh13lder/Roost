"""Vault: certificates, the store (docs/plans/2026-12-03-roost-vault-certificates.md C1, C5, Contract): sealed rows
with no password, listed without the bundle, found for a page their Use on sites serve, never another user's, a
cap, and one live install per bot that the sweep finds when it is old."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from cert_helpers import HOLDER, ISSUER, P12_PASSWORD, make_p12

from roost.config import load_config
from roost.constants import VAULT_CERT_INSTALL_MAX_MIN, VAULT_CERTS_MAX
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import MIGRATIONS, latest_version
from roost.gateway.auth import register_user
from roost.migrate.lazyclaw.constants import SUPPORTED_SCHEMA_VERSIONS
from roost.vault.cert_file import open_certificate
from roost.vault.certificates import (
    CertificateNotFound, CertificatesFull, NewCertificate, VaultCertificateStore,
)

_OPENED = open_certificate(make_p12(), P12_PASSWORD)


def _new(label: str = "My FNMT", sites: tuple[str, ...] = ("gob.es", "seg-social.es")) -> NewCertificate:
    return NewCertificate(label=label, sites=sites, opened=_OPENED)


@pytest.fixture
async def rig():
    cfg = load_config()
    await init_db(cfg)
    alice = await register_user(cfg, "alice", "pw-123456")
    bob = await register_user(cfg, "bob", "pw-123456")
    return cfg, VaultCertificateStore(cfg), alice.id, bob.id


def _rows(cfg, table: str = "vault_certificates") -> list[dict]:
    db = sqlite3.connect(get_db_path(cfg))
    try:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(f"SELECT * FROM {table}").fetchall()]
    finally:
        db.close()


def test_migration_54_is_the_latest_and_the_importer_knows_it():
    assert [m.version for m in MIGRATIONS].count(54) == 1 and latest_version() >= 54
    assert 54 in SUPPORTED_SCHEMA_VERSIONS


async def test_a_saved_certificate_is_sealed_and_listed_without_its_bundle(rig):
    cfg, store, alice, _ = rig
    saved = await store.save(alice, _new())
    assert (saved.label, saved.holder, saved.issuer, saved.sites) == ("My FNMT", HOLDER, ISSUER,
                                                                     ("gob.es", "seg-social.es"))
    assert saved.not_after == _OPENED.not_after and saved.last_used_at is None
    assert not hasattr(saved, "bundle")
    raw = _rows(cfg)[0]
    for column in ("label", "holder", "issuer", "sites", "bundle"):
        assert raw[column].startswith("enc:v2:"), column
    assert raw["not_after"] == _OPENED.not_after
    text = repr(raw)
    assert "PRIVATE KEY" not in text and "gob.es" not in text and "ANA" not in text and P12_PASSWORD not in text
    assert [c.id for c in await store.list(alice)] == [saved.id]
    assert await store.one(alice, saved.id) == saved


async def test_the_bundle_opens_only_for_its_owner_and_never_in_a_repr(rig):
    _, store, alice, bob = rig
    saved = await store.save(alice, _new())
    secret = await store.bundle(alice, saved.id)
    assert secret.bundle == _OPENED.bundle and "PRIVATE KEY" not in repr(secret)
    assert secret.holder == HOLDER and secret.sites == ("gob.es", "seg-social.es")
    with pytest.raises(CertificateNotFound):
        await store.bundle(bob, saved.id)


async def test_another_user_never_sees_patches_or_deletes_it(rig):
    _, store, alice, bob = rig
    saved = await store.save(alice, _new())
    assert await store.list(bob) == ()
    for call in (store.one(bob, saved.id), store.patch(bob, saved.id, label="x"), store.delete(bob, saved.id)):
        with pytest.raises(CertificateNotFound):
            await call
    assert await store.for_host(bob, "sede.dgt.gob.es") == ()
    assert len(await store.list(alice)) == 1


async def test_patch_label_and_sites_and_delete(rig):
    _, store, alice, _ = rig
    saved = await store.save(alice, _new())
    relabelled = await store.patch(alice, saved.id, label="Work cert")
    assert (relabelled.label, relabelled.sites) == ("Work cert", saved.sites)
    moved = await store.patch(alice, saved.id, sites=("agenciatributaria.gob.es",))
    assert (moved.label, moved.sites) == ("Work cert", ("agenciatributaria.gob.es",))
    await store.delete(alice, saved.id)
    assert await store.list(alice) == ()
    with pytest.raises(CertificateNotFound):
        await store.delete(alice, saved.id)


@pytest.mark.parametrize("page, served", [
    ("gob.es", True), ("sede.dgt.gob.es", True), ("www.seg-social.es", True), ("notgob.es", False),
    ("gob.es.evil.com", False), ("es", False), ("", False),
])
async def test_for_host_uses_the_use_on_sites(rig, page, served):
    _, store, alice, _ = rig
    saved = await store.save(alice, _new())
    found = await store.for_host(alice, page)
    assert [c.id for c in found] == ([saved.id] if served else [])


async def test_mark_used_sets_the_time(rig):
    _, store, alice, bob = rig
    saved = await store.save(alice, _new())
    await store.mark_used(bob, saved.id)
    assert (await store.one(alice, saved.id)).last_used_at is None
    await store.mark_used(alice, saved.id)
    assert (await store.one(alice, saved.id)).last_used_at is not None


async def test_the_vault_holds_at_most_the_cap(rig):
    _, store, alice, bob = rig
    for n in range(VAULT_CERTS_MAX):
        await store.save(alice, _new(label=f"c{n}"))
    with pytest.raises(CertificatesFull):
        await store.save(alice, _new())
    assert (await store.save(bob, _new())).label == "My FNMT"


async def test_one_install_per_bot_found_dropped_and_swept(rig):
    cfg, store, alice, bob = rig
    cert = await store.save(alice, _new())
    first = await store.record_install(alice, "bot-1", cert.id, "item-1")
    assert (first.bot_id, first.certificate_id, first.clear_after_item_id) == ("bot-1", cert.id, "item-1")
    again = await store.record_install(alice, "bot-1", cert.id, "item-2")
    assert again.clear_after_item_id == "item-2" and len(_rows(cfg, "cert_installs")) == 1
    assert (await store.install_for(alice, "bot-1")) == again
    assert await store.install_for(bob, "bot-1") is None
    assert await store.installs_due(datetime.now(timezone.utc)) == ()
    later = datetime.now(timezone.utc) + timedelta(minutes=VAULT_CERT_INSTALL_MAX_MIN + 1)
    assert [i.bot_id for i in await store.installs_due(later)] == ["bot-1"]
    assert [i.bot_id for i in await store.all_installs()] == ["bot-1"]
    assert await store.drop_install(bob, "bot-1") is False
    assert await store.drop_install(alice, "bot-1") is True
    assert await store.all_installs() == ()


async def test_an_install_needs_the_users_own_certificate(rig):
    _, store, alice, bob = rig
    cert = await store.save(alice, _new())
    with pytest.raises(CertificateNotFound):
        await store.record_install(bob, "bot-9", cert.id, None)
    await store.record_install(alice, "bot-1", cert.id, None)
    bobs = await store.save(bob, _new())
    with pytest.raises(CertificateNotFound):
        await store.record_install(bob, "bot-1", bobs.id, None)     # another user's bot row is never taken over
    assert (await store.install_for(alice, "bot-1")).certificate_id == cert.id
