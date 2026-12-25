"""Files sent to bots: upload, download, and files on messages."""

from __future__ import annotations

import httpx
import pytest

from roost.config import load_config
from roost.constants import CHAT_FILES_PER_MESSAGE
from roost.db.connection import db_session, init_db
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.talk.store import TalkStore
from team_helpers import make_bot

ORIGIN = {"Origin": "http://127.0.0.1:18800"}
PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\n%%EOF"


@pytest.fixture
async def rig():
    cfg = load_config()
    await init_db(cfg)
    app = create_app()
    await register_user(cfg, "alice", "pw-123456")
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test")
    await client.post("/api/auth/login", json={"username": "alice", "password": "pw-123456"}, headers=ORIGIN)
    user_id = (await client.get("/api/auth/me")).json()["id"]
    bot = await make_bot(cfg, user_id, "Gela")
    thread = (await client.post(f"/api/bots/{bot.id}/chat", headers=ORIGIN)).json()
    yield cfg, client, thread["id"]
    await client.aclose()


def _up(client, thread_id, data=PDF, name="contract.pdf"):
    return client.post(f"/api/threads/{thread_id}/files", files={"file": (name, data, "application/pdf")}, headers=ORIGIN)


async def test_upload_refuses_an_unknown_kind_and_a_too_big_file_in_plain_words(rig, monkeypatch):
    _, client, thread_id = rig
    bad = await _up(client, thread_id, b"PK\x03\x04junk", "a.zip")
    assert bad.status_code == 415 and bad.json()["detail"] == "Roost can't read this kind of file yet."
    monkeypatch.setattr("roost.gateway.routes.files.CHAT_FILE_MAX_BYTES", 10)
    big = await _up(client, thread_id)
    assert big.status_code == 413


async def test_the_too_big_words_name_25_mb(rig):
    from roost.gateway.routes.files import TOO_BIG_TEXT
    assert TOO_BIG_TEXT == "That file is bigger than 25 MB."


async def test_another_users_file_is_404_everywhere(rig):
    cfg, client, thread_id = rig
    up = (await _up(client, thread_id)).json()
    other = await register_user(cfg, "bob", "pw-123456")
    bob_bot = await make_bot(cfg, other.id, "Bob's")
    bob_thread = await TalkStore(cfg).create_thread(other.id, bob_bot.id)
    assert (await _up(client, bob_thread.id)).status_code == 404
    bob = httpx.AsyncClient(transport=client._transport, base_url="http://roost.test")
    await bob.post("/api/auth/login", json={"username": "bob", "password": "pw-123456"}, headers=ORIGIN)
    assert (await bob.get(f"/api/files/{up['id']}")).status_code == 404
    bob_chat = (await bob.post(f"/api/bots/{bob_bot.id}/chat", headers=ORIGIN)).json()["id"]
    sent = await bob.post(f"/api/threads/{bob_chat}/messages", json={"text": "", "file_ids": [up["id"]]}, headers=ORIGIN)
    assert sent.status_code == 404
    await bob.aclose()


async def test_a_sent_message_lists_its_files_and_the_file_downloads(rig):
    _, client, thread_id = rig
    up = (await _up(client, thread_id, name="a/b\\contract.pdf")).json()
    assert up["name"] == "abcontract.pdf" and up["kind"] == "pdf"
    sent = await client.post(f"/api/threads/{thread_id}/messages", json={"text": "", "file_ids": [up["id"]]}, headers=ORIGIN)
    assert sent.status_code == 202
    mine = [m for m in (await client.get(f"/api/threads/{thread_id}/messages")).json() if m["role"] == "user"][-1]
    assert mine["files"][0]["name"] == "abcontract.pdf" and mine["media"] == []
    got = await client.get(f"/api/files/{up['id']}")
    assert got.content == PDF and got.headers["content-type"] == "application/pdf"
    assert "filename*=UTF-8''abcontract.pdf" in got.headers["content-disposition"]


async def test_a_message_without_files_has_an_empty_list(rig):
    _, client, thread_id = rig
    await client.post(f"/api/threads/{thread_id}/messages", json={"text": "hi"}, headers=ORIGIN)
    mine = [m for m in (await client.get(f"/api/threads/{thread_id}/messages")).json() if m["role"] == "user"][-1]
    assert mine["files"] == []


async def test_eleven_files_on_one_message_are_refused(rig):
    _, client, thread_id = rig
    ids = [(await _up(client, thread_id)).json()["id"] for _ in range(CHAT_FILES_PER_MESSAGE + 1)]
    sent = await client.post(f"/api/threads/{thread_id}/messages", json={"text": "", "file_ids": ids}, headers=ORIGIN)
    assert sent.status_code == 400


async def test_a_damaged_file_is_a_plain_500_not_an_empty_200(rig):
    cfg, client, thread_id = rig
    up = (await _up(client, thread_id)).json()
    async with db_session(cfg) as db:
        await db.execute("UPDATE chat_files SET blob = 'enc:v2:AAAA:AAAA' WHERE id = ?", (up["id"],))
        await db.commit()
    got = await client.get(f"/api/files/{up['id']}")
    assert got.status_code == 500 and got.json()["detail"] == "Roost couldn't open this file."


async def test_a_picture_sent_as_a_file_is_refused_with_the_picture_hint(rig):
    import io

    from PIL import Image
    _, client, thread_id = rig
    png = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(png, format="PNG")
    out = await _up(client, thread_id, png.getvalue(), "photo.png")
    assert out.status_code == 415 and out.json()["detail"] == "Send pictures with Add a picture."


async def test_unusable_file_ids_say_upload_them_again_and_stay_404(rig):
    _, client, thread_id = rig
    sent = await client.post(f"/api/threads/{thread_id}/messages", json={"text": "", "file_ids": ["nope"]},
                             headers=ORIGIN)
    assert sent.status_code == 404 and sent.json()["detail"] == "Those files can't be sent: upload them again."


async def test_too_many_files_on_a_message_says_up_to_10_at_a_time(rig):
    from roost.gateway.routes.threads import TOO_MANY_FILES_TEXT
    assert TOO_MANY_FILES_TEXT == "Up to 10 files at a time."


async def test_a_thread_cant_pile_up_loose_uploads(rig, monkeypatch):
    _, client, thread_id = rig
    monkeypatch.setattr("roost.gateway.routes.files.CHAT_FILE_UPLOADS_PER_WINDOW", 2)
    assert (await _up(client, thread_id)).status_code == 200
    assert (await _up(client, thread_id)).status_code == 200
    third = await _up(client, thread_id)
    assert third.status_code == 429
    assert third.json()["detail"] == "That's a lot of files at once. Send these first, then add more."


async def test_the_upload_window_counts_only_this_threads_recent_loose_files(rig):
    from datetime import datetime, timedelta, timezone

    from roost.files.store import ChatFileStore
    cfg, client, thread_id = rig
    user_id = (await client.get("/api/auth/me")).json()["id"]
    first = (await _up(client, thread_id)).json()
    await _up(client, thread_id)
    store = ChatFileStore(cfg)
    assert await store.loose_since(user_id, thread_id, 600) == 2
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    async with db_session(cfg) as db:
        await db.execute("UPDATE chat_files SET created_at = ? WHERE id = ?", (old, first["id"]))
        await db.commit()
    assert await store.loose_since(user_id, thread_id, 600) == 1
    assert await store.loose_since("someone-else", thread_id, 600) == 0
