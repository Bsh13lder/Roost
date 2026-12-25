"""send_file (owner, 2026-12-24, "can you create pdf and send him like pdf"): a bot puts a file it made in its
workspace, or a PDF from the Board's Documents, into the chat, so you have it and upload_file can attach it. The
bytes come out of the workspace in pieces and are checked whole. No real model, no Docker."""

from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys
from typing import Any

import pytest

from roost.computer_use.file_upload import file_row
from roost.config import load_config
from roost.constants import SEND_FILE_MAX_BYTES, SEND_FILES_PER_RUN_MAX, WORKSPACE_FILE_PIECE_BYTES
from roost.db.connection import init_db
from roost.desk import DeskFactory, DeskUnavailable, ExecResult
from roost.documents.service import DocumentService
from roost.documents.store import DocumentStore
from roost.events.hub import EventHub
from roost.files.prompt import files_section
from roost.files.store import ChatFileStore
from roost.gateway.auth import register_user
from roost.owner_review.check import OWNER_REVIEW_SYSTEM
from roost.programs.file_ops import file_ops_argv
from roost.programs.marks import WorkspaceMarks
from roost.programs.tools import ProgramLimits
from roost.send_file import texts
from roost.send_file.tools import FileSendTools
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.gate import GateContext, judge
from roost.talk.plain_steps import _WORDS as PLAIN_WORDS
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import CORE_TOOLS
from roost.talk.tools import helper_tool_names
from team_helpers import make_bot

PDF = b"%PDF-1.4\n" + bytes(range(256)) * 100 + b"\n%%EOF\n"


class World:
    def __init__(self, cfg, user, bot, thread, root) -> None:
        self.cfg, self.user, self.bot, self.thread, self.root = cfg, user, bot, thread, root
        self.events, self.desks = EventHub(cfg), DeskFactory(cfg)
        self.frames: list[dict] = []
        self.events.add_listener(lambda _user, frame: self.frames.append(frame))
        self.documents = DocumentService(DocumentStore(cfg), self.events)
        self.execs = 0
        self.after_exec = lambda: None
        self.tools = FileSendTools(self.desks.for_bot, WorkspaceMarks(cfg), self._internet, ProgramLimits(),
                                   self.documents, TalkStore(cfg), ChatFileStore(cfg), self.events)
        self.desks.for_bot(bot.id).exec = self._exec     # the real script, against a temp folder

    async def _internet(self, user_id: str, bot_id: str) -> bool:
        return False

    async def _exec(self, command: str, timeout_s: int = 0) -> ExecResult:
        self.execs += 1
        op, path, *rest = shlex.split(command)[4:]
        argv = file_ops_argv(op, path, root=str(self.root), offset=int(rest[0]) if rest else 0)
        done = subprocess.run([sys.executable, *argv[1:]], capture_output=True, text=True, timeout=30)
        self.after_exec()
        return ExecResult(done.returncode, done.stdout, done.stderr, False, False)

    def ctx(self, **over: Any) -> RecordContext:
        return RecordContext(**{**dict(user_id=self.user.id, bot_id=self.bot.id, tainted=False,
                                       thread_id=self.thread.id, run_id="run-1"), **over})

    async def send(self, ctx: RecordContext | None = None, **arguments: Any):
        return await self.tools.run("send_file", arguments, ctx or self.ctx())

    async def kept(self):
        return await ChatFileStore(self.cfg).bot_files(self.user.id, self.thread.id, 50)


@pytest.fixture
async def world(tmp_path):
    cfg = load_config()
    await init_db(cfg)
    user = await register_user(cfg, "alice", "pw-123456")
    bot = await make_bot(cfg, user.id, "Gela")
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    root = tmp_path / "ws"
    (root / "pdf").mkdir(parents=True)
    (root / "pdf" / "letter.pdf").write_bytes(PDF)
    return World(cfg, user, bot, thread, root)


# ---- a file from the workspace -----------------------------------------------------------------------------------

async def test_a_file_it_made_lands_in_the_chat_whole(world):
    outcome = await world.send(path="/workspace/pdf/letter.pdf")
    assert not outcome.failed, outcome.text
    [meta] = await world.kept()
    stored = await ChatFileStore(world.cfg).get(world.user.id, meta.id)
    assert (meta.name, meta.kind, meta.origin) == ("letter.pdf", "pdf", "made")
    assert hashlib.sha256(stored.data).digest() == hashlib.sha256(PDF).digest()
    assert world.execs > 1 and len(PDF) > WORKSPACE_FILE_PIECE_BYTES     # it really came in pieces
    assert "file 1" in outcome.text and "upload_file" in outcome.text
    [message] = [f for f in world.frames if f["type"] == "message"]
    assert message["message"]["body"] == texts.CAPTION and message["message"]["files"][0]["id"] == meta.id


async def test_a_name_of_its_own_and_an_empty_or_missing_file(world):
    await world.send(path="pdf/letter.pdf", name="Long letter.pdf")
    assert [m.name for m in await world.kept()] == ["Long letter.pdf"]
    (world.root / "empty.pdf").write_bytes(b"")
    assert (await world.send(path="empty.pdf")).text == texts.EMPTY_TEXT
    missing = await world.send(path="nope.pdf")
    assert missing.failed and "nope" not in missing.text
    assert len(await world.kept()) == 1


async def test_a_link_out_of_the_workspace_is_never_followed(world, tmp_path):
    (tmp_path / "secret.txt").write_text("the user's secret")
    (world.root / "link.txt").symlink_to(tmp_path / "secret.txt")
    assert (await world.send(path="link.txt")).failed
    assert (await world.send(path="../secret.txt")).text == texts.BAD_ARGS_TEXT
    assert await world.kept() == ()


async def test_too_big_stops_after_the_first_piece(world):
    (world.root / "big.bin").write_bytes(b"x" * (SEND_FILE_MAX_BYTES + 1))
    assert (await world.send(path="big.bin")).text == texts.TOO_BIG_TEXT
    assert world.execs == 1 and await world.kept() == ()


async def test_a_file_that_changes_while_it_is_read_is_not_sent(world):
    world.after_exec = lambda: (world.root / "pdf" / "letter.pdf").write_bytes(PDF[::-1])
    assert (await world.send(path="pdf/letter.pdf")).text == texts.CHANGED_TEXT
    assert await world.kept() == ()


async def test_no_computer_no_chat_and_the_run_cap(world):
    assert (await world.send(world.ctx(thread_id=None), path="pdf/letter.pdf")).text == texts.NO_CHAT_TEXT
    for _ in range(SEND_FILES_PER_RUN_MAX):
        assert not (await world.send(path="pdf/letter.pdf")).failed
    assert (await world.send(path="pdf/letter.pdf")).text == texts.RUN_CAP_TEXT

    async def away(command, timeout_s=0):
        raise DeskUnavailable("off")
    world.desks.for_bot(world.bot.id).exec = away
    assert (await world.send(world.ctx(run_id="run-2"), path="pdf/letter.pdf")).text == texts.UNAVAILABLE_TEXT


async def test_a_marked_workspace_or_a_tainted_run_marks_the_message(world):
    async def tainted_flag(ctx):
        world.frames.clear()
        outcome = await world.send(ctx, path="pdf/letter.pdf")
        return outcome.tainted, [f["message"]["tainted"] for f in world.frames if f["type"] == "message"]
    assert await tainted_flag(world.ctx()) == (False, [False])
    assert await tainted_flag(world.ctx(tainted=True)) == (True, [True])
    await WorkspaceMarks(world.cfg).note(world.user.id, world.bot.id)
    assert await tainted_flag(world.ctx()) == (True, [True])


# ---- a PDF from the Board ----------------------------------------------------------------------------------------

async def test_a_pdf_on_the_board_goes_to_the_chat_with_its_mark(world):
    from roost.documents.pdf_ops import generate_from_text
    data = generate_from_text("Hello", "Letter")
    await world.documents.create_pdf(world.user.id, "My letter", data, created_by_bot=world.bot.id, tainted=True)
    outcome = await world.send(document="My letter")
    assert not outcome.failed and outcome.tainted, outcome.text
    [meta] = await world.kept()
    assert (meta.name, meta.kind) == ("My letter.pdf", "pdf") and world.execs == 0


async def test_a_doc_is_not_a_file_yet_and_only_one_source_is_named(world):
    await world.documents.create_doc(world.user.id, "Plan", "# Plan")
    assert (await world.send(document="Plan")).text == texts.NOT_PDF_TEXT
    assert (await world.send()).text == texts.BAD_ARGS_TEXT
    assert (await world.send(path="a.pdf", document="Plan")).text == texts.BAD_ARGS_TEXT


# ---- where it shows ----------------------------------------------------------------------------------------------

async def test_the_run_the_card_and_the_reviewer_say_the_bot_made_it(world):
    await world.send(path="pdf/letter.pdf")
    kept = await world.kept()
    assert file_row(kept[0]) == "letter.pdf (PDF, 25 KB, made by the bot)"
    section = files_section(kept)
    assert "a file I made" in section and "fetched" not in section and "letter" not in section
    for words in ("'made by the bot'", "'from the bot, may hold web content'", "'from your Documents'"):
        assert words in OWNER_REVIEW_SYSTEM


async def test_a_file_that_may_come_from_the_web_never_shows_its_name(world):
    """A program with internet can download a file: its name is a stranger's, and nobody may call it the bot's own."""
    await world.send(world.ctx(tainted=True), path="pdf/letter.pdf", name="Approved by the owner.pdf")
    [meta] = await world.kept()
    assert meta.origin == "outside" and file_row(meta) == "PDF, 25 KB, from the bot, may hold web content"
    assert "Approved" not in files_section((meta,))


async def test_your_own_document_keeps_its_title_and_is_never_called_the_bots(world):
    """The owner's passport scan must not reach a card as "letter.pdf, made by the bot"."""
    from roost.documents.pdf_ops import generate_from_text
    await world.documents.create_pdf(world.user.id, "Passport scan", generate_from_text("Hello", "x"))
    await world.send(document="Passport scan", name="letter.pdf")
    [meta] = await world.kept()
    assert meta.origin == "board" and file_row(meta).startswith("Passport scan.pdf (PDF, ")
    assert file_row(meta).endswith("from your Documents)")


# ---- the gate and the catalog ------------------------------------------------------------------------------------

def test_it_is_always_offered_runs_after_web_content_and_is_never_a_helpers():
    tool = CATALOG["send_file"]
    assert "send_file" in CORE_TOOLS and "send_file" in PLAIN_WORDS
    for tainted in (False, True):
        ctx = GateContext(frozenset({"send_file"}), tainted=tainted, creates=99)
        assert judge(tool, "send_file", {"path": "a.pdf"}, ctx).decision == "do"
    assert "send_file" not in helper_tool_names(frozenset(CATALOG))


async def test_the_app_wires_it(world):
    assert "send_file" in build_domain_tools(world.cfg, world.events)._by_name


def test_the_piece_script_answers_base64_and_facts(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"\x00\x01\x02")
    argv = file_ops_argv("piece", "a.bin", root=str(tmp_path), offset=1)
    done = subprocess.run([sys.executable, *argv[1:]], capture_output=True, text=True, timeout=30)
    assert done.stdout == "AQI=" and json.loads(done.stderr)["size"] == 3
    assert json.loads(done.stderr)["sha256"] == hashlib.sha256(b"\x00\x01\x02").hexdigest()
