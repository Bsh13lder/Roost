"""Schema v52 (docs/plans/2026-11-25-roost-smart-reviewer-2.md, Task 2): ``review_skips`` supersedes v51's
``routine_skips`` (routine, handoff and room skips), and ``routine_allowances.host`` for per-host act allowances.

The v51 rows are copied with their ids, states and sealed steps byte-for-byte (``migrated = 1``); they stay readable
under their v51 AAD."""

from __future__ import annotations

import logging
import sqlite3

import aiosqlite
import pytest

from roost.approvals.models import ArgRow, PendingCall, steps_json
from roost.config import load_config
from roost.crypto.encryption import encrypt, user_aad
from roost.crypto.key_manager import get_user_dek
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import MIGRATIONS, _apply_one, latest_version
from roost.gateway.auth import register_user
from roost.migrate.lazyclaw.constants import SUPPORTED_SCHEMA_VERSIONS
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.talk.store import TalkStore
from team_helpers import make_bot

SECRET = "Quarterly plan with a secret word: zebra"


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _con(cfg) -> sqlite3.Connection:
    return sqlite3.connect(get_db_path(cfg))


async def _rig(cfg):
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Helper")
    routine = await RoutineStore(cfg, TalkStore(cfg)).create(
        user.id,
        RoutineDraft(
            bot_id=bot.id,
            name="Tidy",
            instructions="Tidy my tasks.",
            schedule=parse_schedule({"kind": "times", "days": [1], "times": ["10:00"]}),
            created_by="user",
        ),
    )
    return user, bot, routine


def _step() -> PendingCall:
    return PendingCall(
        tool="delete_task",
        arguments={"task_id": "t1", "note": SECRET},
        topic=None,
        title="Delete a task",
        rows=(ArgRow("note", "Note", SECRET),),
    )


async def _v51_row(cfg, user, bot, routine, skip_id: str, state: str) -> str:
    """A row as v51's store wrote it: sealed under ``routine_skips:steps``. Returns the sealed value."""
    dek = await get_user_dek(cfg, user.id)
    sealed = encrypt(
        steps_json((_step(),)), dek, user_aad(user.id, "routine_skips:steps")
    )
    con = _con(cfg)
    try:
        con.execute(
            "INSERT INTO routine_skips (id, user_id, bot_id, routine_id, run_id, thread_id, tool, state, steps, "
            "created_at, closed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                skip_id,
                user.id,
                bot.id,
                routine.id,
                "run1",
                routine.thread_id,
                "delete_task",
                state,
                sealed,
                "2026-11-24T10:00:00+00:00",
                None if state == "open" else "2026-11-24T11:00:00+00:00",
            ),
        )
        con.commit()
    finally:
        con.close()
    return sealed


async def _apply_v52(cfg) -> None:
    (v52,) = [m for m in MIGRATIONS if m.version == 52]
    async with aiosqlite.connect(get_db_path(cfg)) as db:
        await _apply_one(db, v52)


def test_migration_52_is_listed_once_and_the_importer_knows_it():
    versions = [m.version for m in MIGRATIONS]
    assert (
        versions.count(52) == 1
        and versions == sorted(versions)
        and latest_version() >= 52
    )
    assert 52 in SUPPORTED_SCHEMA_VERSIONS


async def test_migration_52_creates_review_skips_and_copies_v51_rows(cfg):
    user, bot, routine = await _rig(cfg)
    sealed_open = await _v51_row(cfg, user, bot, routine, "skip-open", "open")
    sealed_done = await _v51_row(cfg, user, bot, routine, "skip-done", "done")
    await _apply_v52(cfg)
    await _apply_v52(cfg)  # idempotent: a second run copies nothing twice
    con = _con(cfg)
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 52
        rows = con.execute(
            "SELECT id, state, source, migrated, routine_id, steps, chat_thread_id, act_host FROM review_skips "
            "ORDER BY id"
        ).fetchall()
        allowance_columns = {
            row[1] for row in con.execute("PRAGMA table_info(routine_allowances)")
        }
        indexes = {row[1] for row in con.execute("PRAGMA index_list(review_skips)")}
    finally:
        con.close()
    assert rows == [
        ("skip-done", "done", "routine", 1, routine.id, sealed_done, None, None),
        ("skip-open", "open", "routine", 1, routine.id, sealed_open, None, None),
    ]
    assert "host" in allowance_columns
    assert {"idx_review_skips_user", "idx_review_skips_routine"} <= indexes


async def test_v52_copies_routine_skips_readable(cfg, caplog):
    user, bot, routine = await _rig(cfg)
    await _v51_row(cfg, user, bot, routine, "skip-open", "open")
    await _apply_v52(cfg)
    caplog.set_level(logging.WARNING)
    skip = await RoutineReviewStore(cfg).get_skip(user.id, "skip-open")
    assert [
        r for r in caplog.records if r.levelno >= logging.WARNING
    ] == []  # read under its own seal, once
    assert skip is not None and skip.step == _step() and skip.source == "routine"
    assert skip.routine_id == routine.id and skip.state == "open"


async def test_review_skips_takes_only_known_sources_and_states(cfg):
    user, bot, _routine = await _rig(cfg)
    con = _con(cfg)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO review_skips (id, user_id, bot_id, routine_id, source, run_id, thread_id, tool, state, "
                "steps, created_at) VALUES ('x', ?, ?, NULL, 'web', 'r', 't', 'delete_task', 'open', 'enc:v2:x', "
                "'2026-11-25T00:00:00+00:00')",
                (user.id, bot.id),
            )
    finally:
        con.close()
