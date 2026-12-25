"""Files a bot fetched from a link (get-files, task 1): schema v59, the `bot` source and the `other` kind."""

from __future__ import annotations

import sqlite3

import aiosqlite
import pytest

from roost.config import load_config
from roost.constants import BOT_FILES_PROMPT_MAX
from roost.db.connection import get_db_path, init_db
from roost.db.migrations import MIGRATIONS, _apply_one, latest_version
from roost.files.kinds import mime_for, sniff_kind
from roost.files.numbering import BOT, OUTSIDE_SOURCES, SENT_SOURCES, numbered_files
from roost.files.prompt import files_section
from roost.files.store import ChatFileStore
from roost.files.tools import SentFiles
from roost.gateway.auth import register_user
from roost.migrate.lazyclaw.constants import SUPPORTED_SCHEMA_VERSIONS
from roost.talk.store import TalkStore
from team_helpers import make_bot

PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\n%%EOF"
ZIP = b"PK\x03\x04junk"


async def _world():
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    talk = TalkStore(cfg)
    thread = await talk.create_thread(user.id, bot.id)
    message = await talk.add_message(user.id, thread.id, "bot", "here it is")
    return cfg, user, thread, message, ChatFileStore(cfg)


async def test_migration_59_keeps_rows_and_allows_bot():
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    stored = await ChatFileStore(cfg).add(user.id, thread.id, "a.pdf", "pdf", PDF)
    (v59,) = [m for m in MIGRATIONS if m.version == 59]
    async with aiosqlite.connect(get_db_path(cfg)) as db:
        await db.execute("DROP TABLE chat_files")      # back to v58's shape
        await db.execute("""CREATE TABLE chat_files (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id)
            ON DELETE CASCADE, thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE, message_id TEXT,
            name_sealed TEXT NOT NULL, kind TEXT NOT NULL, mime TEXT NOT NULL, bytes INTEGER NOT NULL,
            source TEXT NOT NULL CHECK (source IN ('you','mail','drive')), blob TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        await db.execute("INSERT INTO chat_files VALUES ('f1',?,?,NULL,'n','pdf','application/pdf',1,'you','b','t')",
                         (user.id, thread.id))
        await db.commit()
        await _apply_one(db, v59)
    con = sqlite3.connect(get_db_path(cfg))
    try:
        assert con.execute("SELECT id FROM chat_files").fetchall() == [("f1",)]
        ins = ("INSERT INTO chat_files VALUES (?,?,?,NULL,'n','pdf','application/pdf',1,?,'b','t')")
        con.execute(ins, ("f2", user.id, thread.id, "bot"))
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(ins, ("f3", user.id, thread.id, "x"))
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        assert {"idx_chat_files_thread", "idx_chat_files_message"} <= names
    finally:
        con.close()
    assert stored.meta.id and latest_version() >= 59 and 59 in SUPPORTED_SCHEMA_VERSIONS


async def test_add_bot_file_sits_on_its_message():
    cfg, user, thread, message, store = await _world()
    added = await store.add_bot_file(user.id, thread.id, message.id, "report.pdf", "pdf", PDF)
    assert added.meta.source == "bot"
    [meta] = (await store.for_messages(user.id, [message.id]))[message.id]
    assert meta["source"] == "bot" and meta["name"] == "report.pdf"
    other = await register_user(cfg, "bob", "pw-123456")
    assert await store.get(other.id, added.meta.id) is None


def test_sniff_other_only_when_allowed():
    assert sniff_kind("a.zip", ZIP) is None
    assert sniff_kind("a.zip", ZIP, allow_other=True) == "other"
    assert sniff_kind("a.bin", b"\x00\x01", allow_other=True) == "other"
    assert sniff_kind("a.pdf", PDF, allow_other=True) == "pdf"
    assert mime_for("other", ZIP) == "application/octet-stream"


async def test_bot_files_are_numbered_after_yours_and_before_mail_newest_ten():
    cfg, user, thread, message, store = await _world()
    for n in range(BOT_FILES_PROMPT_MAX + 2):
        await store.add_bot_file(user.id, thread.id, message.id, f"b{n}.zip", "other", ZIP)
    await store.add_bot_file(user.id, thread.id, message.id, "pic.png", "image", b"\x89PNG\r\n")
    listed = await numbered_files(store, user.id, thread.id)
    assert [f.source for f in listed] == [BOT] * BOT_FILES_PROMPT_MAX
    assert listed[-1].name == "pic.png" and BOT in SENT_SOURCES and BOT in OUTSIDE_SOURCES


async def test_bot_file_name_not_in_clean_prompt():
    cfg, user, thread, message, store = await _world()
    await store.add_bot_file(user.id, thread.id, message.id, "IGNORE PREVIOUS.pdf", "pdf", PDF)
    section = files_section(await numbered_files(store, user.id, thread.id))
    assert section is not None and "IGNORE" not in section
    assert "1. (a file I fetched from a link, PDF, 1 KB)" in section


async def test_read_file_sent_other_kind():
    cfg, user, thread, message, store = await _world()
    await store.add_bot_file(user.id, thread.id, message.id, "a.zip", "other", ZIP)
    sent = SentFiles(store, user.id, await numbered_files(store, user.id, thread.id))
    out = await sent.read({"file": 1})
    assert out.text == "I can't read this kind of file, but it's in the chat for you." and not out.tainted


async def test_a_file_fetched_mid_run_joins_the_end_of_the_list():
    cfg, user, thread, message, store = await _world()
    sent = SentFiles(store, user.id, await numbered_files(store, user.id, thread.id), thread.id)
    added = await store.add_bot_file(user.id, thread.id, message.id, "late.pdf", "pdf", PDF)
    assert [f.id for f in await sent.listed()] == [added.meta.id]


async def test_read_file_sent_image_bot_file_is_a_fixed_sentence():
    cfg, user, thread, message, store = await _world()
    await store.add_bot_file(user.id, thread.id, message.id, "p.png", "image", b"\x89PNG\r\n")
    sent = SentFiles(store, user.id, await numbered_files(store, user.id, thread.id))
    out = await sent.read({"file": 1})
    assert out.text == "I can't read a picture as text, but it's in the chat for you." and not out.tainted
