"""Schema v50 (docs/plans/2026-11-08-roost-offline-tasks.md, Offline 2): ``money_expenses.client_id``, the phone's
own id for an expense it added offline, unique per user where it is set."""

from __future__ import annotations

import sqlite3

import aiosqlite
import pytest

from roost.config import load_config
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import MIGRATIONS, _apply_one, latest_version
from roost.migrate.lazyclaw.constants import SUPPORTED_SCHEMA_VERSIONS


def _con() -> sqlite3.Connection:
    return sqlite3.connect(get_db_path(load_config()))


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def test_migration_50_is_listed_once_and_the_importer_knows_it():
    versions = [m.version for m in MIGRATIONS]
    assert versions.count(50) == 1 and versions == sorted(versions)
    assert 50 in SUPPORTED_SCHEMA_VERSIONS and latest_version() in SUPPORTED_SCHEMA_VERSIONS


async def test_a_fresh_database_has_the_column_and_its_unique_index(cfg):
    con = _con()
    try:
        assert "client_id" in {row[1] for row in con.execute("PRAGMA table_info(money_expenses)")}
        indexes = {row[1]: row[2] for row in con.execute("PRAGMA index_list(money_expenses)")}
        assert indexes.get("idx_money_expenses_client_id") == 1
    finally:
        con.close()


async def test_applying_v50_twice_is_harmless(cfg):
    (v50,) = [m for m in MIGRATIONS if m.version == 50]
    async with aiosqlite.connect(get_db_path(cfg)) as db:
        await _apply_one(db, v50)
    con = _con()
    try:
        assert "client_id" in {row[1] for row in con.execute("PRAGMA table_info(money_expenses)")}
    finally:
        con.close()
