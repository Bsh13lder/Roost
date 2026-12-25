"""Files sent to bots: the sealed store and the kind sniffer."""

from __future__ import annotations

import io
import zipfile

import pytest
from PIL import Image

from roost.config import load_config
from roost.db.connection import db_session, init_db
from roost.files.kinds import sniff_kind
from roost.files.store import ChatFileStore, FileDamaged
from roost.gateway.auth import register_user
from roost.talk.store import TalkStore
from team_helpers import make_bot

PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\n%%EOF"


def _zip(member: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(member, "<x/>")
    return buffer.getvalue()


async def test_a_pdf_is_kept_sealed_and_comes_back_whole():
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    store = ChatFileStore(cfg)
    added = await store.add(user.id, thread.id, "contract.pdf", "pdf", PDF)
    async with db_session(cfg) as db:
        row = await (await db.execute("SELECT blob, name_sealed FROM chat_files WHERE id = ?",
                                      (added.meta.id,))).fetchone()
    assert row["blob"].startswith("enc:v2:") and row["name_sealed"].startswith("enc:v2:")
    got = await store.get(user.id, added.meta.id)
    assert got is not None and got.data == PDF and got.meta.name == "contract.pdf" and got.meta.size == len(PDF)
    other = await register_user(cfg, "bob", "pw-123456")
    assert await store.get(other.id, added.meta.id) is None


def test_sniff_kind_reads_magic_not_the_name():
    assert sniff_kind("x.txt", PDF) == "pdf"
    assert sniff_kind("x.pdf", _zip("hello.txt")) is None
    assert sniff_kind("a.docx", _zip("word/document.xml")) == "docx"
    assert sniff_kind("a.xlsx", _zip("xl/workbook.xml")) == "xlsx"
    assert sniff_kind("notes.md", "héllo".encode()) == "markdown"
    assert sniff_kind("t.csv", b"a,b\n1,2") == "csv"
    assert sniff_kind("t.txt", b"\xff\xfe\x00bad") is None
    assert sniff_kind("t.bin", b"plain text") is None
    png = io.BytesIO()
    Image.new("RGB", (4, 4)).save(png, "PNG")
    assert sniff_kind("p.png", png.getvalue()) == "image"


async def test_a_file_already_on_a_message_cannot_join_a_second():
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    talk = TalkStore(cfg)
    thread = await talk.create_thread(user.id, bot.id)
    first = await talk.add_message(user.id, thread.id, role="user", body="one")
    second = await talk.add_message(user.id, thread.id, role="user", body="two")
    store = ChatFileStore(cfg)
    added = await store.add(user.id, thread.id, "contract.pdf", "pdf", PDF)
    assert await store.attach(user.id, thread.id, first.id, [added.meta.id]) is True
    assert await store.attach(user.id, thread.id, second.id, [added.meta.id]) is False
    kept = await store.for_messages(user.id, [first.id, second.id])
    assert [f["name"] for f in kept[first.id]] == ["contract.pdf"] and second.id not in kept
    other = await talk.create_thread(user.id, bot.id)
    loose = await store.add(user.id, thread.id, "b.pdf", "pdf", PDF)
    assert await store.attach(user.id, other.id, second.id, [loose.meta.id]) is False


async def test_a_damaged_blob_is_an_error_never_empty_bytes():
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    store = ChatFileStore(cfg)
    added = await store.add(user.id, thread.id, "contract.pdf", "pdf", PDF)
    async with db_session(cfg) as db:
        await db.execute("UPDATE chat_files SET blob = 'enc:v2:AAAA:AAAA' WHERE id = ?", (added.meta.id,))
        await db.commit()
    with pytest.raises(FileDamaged):
        await store.get(user.id, added.meta.id)
