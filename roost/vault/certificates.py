"""``VaultCertificateStore``: Vault: certificates (owner, 2026-12-03, docs/plans/2026-12-03-roost-vault-certificates.md
C1, C5, Contract). The label, holder, issuer, Use on sites (a JSON list) and the PEM bundle (private key + chain) are
``enc:v2`` under ``vault_certificates:<column>``; ``not_after`` is a plaintext UTC time. The file's password is
never stored. A list never holds the bundle: only ``bundle`` does, and only the install reads it. ``cert_installs``
keeps one live install per bot so it can be removed after its run, by the sweep, or at boot. Every query on a
user's rows names ``user_id``; only the sweep's ``installs_due`` and ``all_installs`` read across users."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Final
from uuid import uuid4

import aiosqlite

from roost.config import Config
from roost.constants import VAULT_CERT_INSTALL_MAX_MIN, VAULT_CERTS_MAX
from roost.crypto.encryption import decrypt_field, encrypt_field, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import db_session
from roost.vault.cert_file import OpenedCertificate
from roost.vault.passwords import host_serves

_LIST_COLUMNS: Final = "id, user_id, label, holder, issuer, sites, not_after, created_at, last_used_at"
_INSTALL_COLUMNS: Final = "bot_id, user_id, certificate_id, clear_after_item_id, installed_at"


class CertificateNotFound(LookupError):
    """No such certificate (or install) for this user."""


class CertificatesFull(RuntimeError):
    """The user already keeps ``VAULT_CERTS_MAX`` certificates."""


@dataclass(frozen=True)
class NewCertificate:
    label: str
    sites: tuple[str, ...]                  # each already ``normalise_cert_site``-d, deduped
    opened: OpenedCertificate


@dataclass(frozen=True)
class SavedCertificate:
    """What a list shows: never the bundle."""

    id: str
    label: str
    holder: str
    issuer: str
    sites: tuple[str, ...]
    not_after: str
    created_at: str
    last_used_at: str | None


@dataclass(frozen=True)
class CertificateBundle:
    """Only for the install; never returned by a route, never in a prompt or a log."""

    id: str
    label: str
    holder: str
    issuer: str
    sites: tuple[str, ...]
    bundle: str = field(repr=False)


@dataclass(frozen=True)
class CertInstall:
    bot_id: str
    user_id: str
    certificate_id: str
    clear_after_item_id: str | None
    installed_at: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _seal(dek: bytes, user_id: str, column: str, value: str) -> str:
    sealed = encrypt_field(value, dek, user_aad(user_id, f"vault_certificates:{column}"))
    if sealed is None:
        raise ValueError("a vault value did not seal")
    return sealed


def _open(dek: bytes, row: aiosqlite.Row, column: str) -> str:
    return decrypt_field(row[column], dek, user_aad(row["user_id"], f"vault_certificates:{column}")) or ""


def _sites(dek: bytes, row: aiosqlite.Row) -> tuple[str, ...]:
    loaded = json.loads(_open(dek, row, "sites") or "[]")
    return tuple(str(site) for site in loaded) if isinstance(loaded, list) else ()


def _saved(dek: bytes, row: aiosqlite.Row) -> SavedCertificate:
    return SavedCertificate(id=row["id"], label=_open(dek, row, "label"), holder=_open(dek, row, "holder"),
                            issuer=_open(dek, row, "issuer"), sites=_sites(dek, row), not_after=row["not_after"],
                            created_at=row["created_at"], last_used_at=row["last_used_at"])


def _install(row: aiosqlite.Row) -> CertInstall:
    return CertInstall(bot_id=row["bot_id"], user_id=row["user_id"], certificate_id=row["certificate_id"],
                       clear_after_item_id=row["clear_after_item_id"], installed_at=row["installed_at"])


class _CertInstalls:
    """The ``cert_installs`` rows: one live install per bot."""

    _config: Config

    async def record_install(self, user_id: str, bot_id: str, certificate_id: str,
                             clear_after_item_id: str | None) -> CertInstall:
        """Record (or replace) this bot's install. ``CertificateNotFound`` when the certificate is not the user's,
        or the bot's row is another user's."""
        async with db_session(self._config) as db:
            owned = await (await db.execute("SELECT 1 FROM vault_certificates WHERE id = ? AND user_id = ?",
                                            (certificate_id, user_id))).fetchone()
            if owned is None:
                raise CertificateNotFound(certificate_id)
            done = await db.execute(
                f"INSERT INTO cert_installs ({_INSTALL_COLUMNS}) VALUES (?,?,?,?,?) ON CONFLICT(bot_id) DO UPDATE SET"
                " certificate_id = excluded.certificate_id, clear_after_item_id = excluded.clear_after_item_id,"
                " installed_at = excluded.installed_at WHERE cert_installs.user_id = excluded.user_id",
                (bot_id, user_id, certificate_id, clear_after_item_id, _now_iso()))
            await db.commit()
        found = await self.install_for(user_id, bot_id) if done.rowcount else None
        if found is None:
            raise CertificateNotFound(certificate_id)
        return found

    async def install_for(self, user_id: str, bot_id: str) -> CertInstall | None:
        async with db_session(self._config) as db:
            row = await (await db.execute(f"SELECT {_INSTALL_COLUMNS} FROM cert_installs WHERE bot_id = ?"
                                          " AND user_id = ?", (bot_id, user_id))).fetchone()
        return _install(row) if row is not None else None

    async def installs_due(self, now: datetime) -> tuple[CertInstall, ...]:
        """Installs older than ``VAULT_CERT_INSTALL_MAX_MIN``, across users (the scheduler's sweep)."""
        cutoff = (now.astimezone(timezone.utc) - timedelta(minutes=VAULT_CERT_INSTALL_MAX_MIN)).isoformat()
        async with db_session(self._config) as db:
            rows = await (await db.execute(f"SELECT {_INSTALL_COLUMNS} FROM cert_installs WHERE installed_at <= ?"
                                           " ORDER BY installed_at", (cutoff,))).fetchall()
        return tuple(_install(row) for row in rows)

    async def all_installs(self) -> tuple[CertInstall, ...]:
        """Every install left, across users (gateway boot removes them all)."""
        async with db_session(self._config) as db:
            rows = await (await db.execute(f"SELECT {_INSTALL_COLUMNS} FROM cert_installs"
                                           " ORDER BY installed_at")).fetchall()
        return tuple(_install(row) for row in rows)

    async def drop_install(self, user_id: str, bot_id: str) -> bool:
        async with db_session(self._config) as db:
            gone = await db.execute("DELETE FROM cert_installs WHERE bot_id = ? AND user_id = ?", (bot_id, user_id))
            await db.commit()
        return gone.rowcount > 0


class VaultCertificateStore(_CertInstalls):
    def __init__(self, config: Config) -> None:
        self._config = config

    async def save(self, user_id: str, new: NewCertificate) -> SavedCertificate:
        """Save a certificate. ``CertificatesFull`` past ``VAULT_CERTS_MAX``."""
        dek = await get_user_dek(self._config, user_id)
        opened = new.opened
        values = {"label": new.label, "holder": opened.holder, "issuer": opened.issuer,
                  "sites": json.dumps(list(new.sites)), "bundle": opened.bundle}
        sealed = {column: _seal(dek, user_id, column, value) for column, value in values.items()}
        cert_id = str(uuid4())
        async with db_session(self._config) as db:
            await db.execute("BEGIN IMMEDIATE")          # the room check and the insert are one step
            try:
                await self._require_room(db, user_id)
                await db.execute(
                    "INSERT INTO vault_certificates (id, user_id, label, holder, issuer, sites, bundle, not_after,"
                    " created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (cert_id, user_id, sealed["label"], sealed["holder"], sealed["issuer"], sealed["sites"],
                     sealed["bundle"], opened.not_after, _now_iso()))
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return await self.one(user_id, cert_id)

    async def list(self, user_id: str) -> tuple[SavedCertificate, ...]:
        dek = await get_user_dek(self._config, user_id)
        async with db_session(self._config) as db:
            rows = await (await db.execute(f"SELECT {_LIST_COLUMNS} FROM vault_certificates WHERE user_id = ?"
                                           " ORDER BY created_at, id", (user_id,))).fetchall()
        return tuple(_saved(dek, row) for row in rows)

    async def one(self, user_id: str, cert_id: str) -> SavedCertificate:
        async with db_session(self._config) as db:
            row = await (await db.execute(f"SELECT {_LIST_COLUMNS} FROM vault_certificates WHERE id = ?"
                                          " AND user_id = ?", (cert_id, user_id))).fetchone()
        if row is None:
            raise CertificateNotFound(cert_id)
        return _saved(await get_user_dek(self._config, user_id), row)

    async def bundle(self, user_id: str, cert_id: str) -> CertificateBundle:
        """The sealed key and chain, only for the install."""
        async with db_session(self._config) as db:
            row = await (await db.execute("SELECT * FROM vault_certificates WHERE id = ? AND user_id = ?",
                                          (cert_id, user_id))).fetchone()
        if row is None:
            raise CertificateNotFound(cert_id)
        dek = await get_user_dek(self._config, user_id)
        return CertificateBundle(id=row["id"], label=_open(dek, row, "label"), holder=_open(dek, row, "holder"),
                                 issuer=_open(dek, row, "issuer"), sites=_sites(dek, row),
                                 bundle=_open(dek, row, "bundle"))

    async def for_host(self, user_id: str, page_host: str) -> tuple[SavedCertificate, ...]:
        """The user's certificates with a Use on site that serves this page's host (``host_serves``)."""
        if not page_host:
            return ()
        return tuple(cert for cert in await self.list(user_id)
                     if any(host_serves(site, page_host) for site in cert.sites))

    async def patch(self, user_id: str, cert_id: str, *, label: str | None = None,
                    sites: tuple[str, ...] | None = None) -> SavedCertificate:
        dek = await get_user_dek(self._config, user_id)
        changes: dict[str, str] = {}
        if label is not None:
            changes["label"] = _seal(dek, user_id, "label", label)
        if sites is not None:
            changes["sites"] = _seal(dek, user_id, "sites", json.dumps(list(sites)))
        if changes:
            sets = ", ".join(f"{column} = ?" for column in changes)     # fixed column names, never caller text
            async with db_session(self._config) as db:
                await db.execute(f"UPDATE vault_certificates SET {sets} WHERE id = ? AND user_id = ?",
                                 (*changes.values(), cert_id, user_id))
                await db.commit()
        return await self.one(user_id, cert_id)

    async def delete(self, user_id: str, cert_id: str) -> None:
        async with db_session(self._config) as db:
            gone = await db.execute("DELETE FROM vault_certificates WHERE id = ? AND user_id = ?", (cert_id, user_id))
            await db.commit()
        if gone.rowcount == 0:
            raise CertificateNotFound(cert_id)

    async def mark_used(self, user_id: str, cert_id: str) -> None:
        async with db_session(self._config) as db:
            await db.execute("UPDATE vault_certificates SET last_used_at = ? WHERE id = ? AND user_id = ?",
                             (_now_iso(), cert_id, user_id))
            await db.commit()

    @staticmethod
    async def _require_room(db: aiosqlite.Connection, user_id: str) -> None:
        row = await (await db.execute("SELECT COUNT(*) FROM vault_certificates WHERE user_id = ?",
                                      (user_id,))).fetchone()
        if row is not None and int(row[0]) >= VAULT_CERTS_MAX:
            raise CertificatesFull()
