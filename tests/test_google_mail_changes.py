"""Sorting Gmail (Google mail and Drive, task 4): label, archive and mark run by the approval mode with an Undo line;
Trash always asks on a card that lists the mail; a tainted routine's Trash is a skip, never run. Google is the
scripted ``MockTransport`` of ``roost/google/fake.py`` and every model a scripted one, never the network."""

from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from approval_helpers import ORIGIN, make_card_rig
from roost.approvals.models import ApprovalState, BotApproval, PendingCall
from roost.approvals.rows import with_rows
from roost.bots.store import BotStore
from roost.config import load_config
from roost.constants import MAIL_CHANGES_PER_RUN_MAX, MAIL_IDS_PER_CALL_MAX
from roost.db.connection import get_db_path, init_db
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.google.accounts_pick import mail_id
from roost.google.fake import FAKE_REFRESH_TOKEN, fake_google_transport
from roost.google.fake_mail import FakeMailbox, fake_message
from roost.google.http import GoogleHttp
from roost.google.mail_activity import MailUndo, UndoRefused, mail_activity_line
from roost.google.models import GoogleApp
from roost.google.store import GoogleStore
from roost.google.tokens import AccessTokens
from roost.google.wiring import GoogleParts, wire_google
from roost.llm.types import ToolCallRequested, TurnDone
from roost.routine_review.guard import SKIP_ONLY_TEXT, RoutineReviewGuard
from roost.routine_review.rules import ROUTINE_REVIEW_TOOLS
from roost.talk.chats import chat_preview
from roost.talk.domain_tools import RecordContext, build_domain_tools
from roost.talk.gate import GateContext, judge
from roost.talk.owner_chat import OWNER_CHAT_MAIL_TOOLS, OWNER_CHAT_TOOLS
from roost.talk.plain_steps import plain_step
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import group_of
from roost.talk.tools import HELPER_DENIED
from roost.talk.verdict import Verdict
from team_helpers import make_bot, say, send, team_model, wait_idle

CLIENT_ID = "123456789-abcdefghij0123.apps.googleusercontent.com"
PASSWORD = "pw-123456"
SORT = ("mail_label", "mail_archive", "mail_mark")


def _mailbox(count: int = 12) -> FakeMailbox:
    return FakeMailbox(tuple(
        fake_message(f"m{n:04d}xx", sender=f"Shop {n} <shop{n}@example.com>", subject=f"Offer {n}",
                     when_ms=1_797_000_000_000 - n * 1000, plain="Buy now.", labels=("INBOX", "UNREAD"))
        for n in range(count)))


class World:
    def __init__(self, cfg, user, bot, thread, store, parts, mailbox, requests, events) -> None:
        self.cfg, self.user, self.bot, self.thread = cfg, user, bot, thread
        self.store, self.parts, self.mailbox, self.requests, self.events = store, parts, mailbox, requests, events
        self.domain = build_domain_tools(cfg, events, google=parts)

    def ctx(self, **over) -> RecordContext:
        fields = dict(user_id=self.user.id, bot_id=self.bot.id, tainted=False, thread_id=self.thread.id,
                      run_id="run-1")
        fields.update(over)
        return RecordContext(**fields)

    async def ids(self, count: int) -> list[str]:
        [account] = await self.store.accounts(self.user.id)
        return [mail_id(account, m["id"]) for m in self.mailbox.messages[:count]]

    def labels(self, n: int) -> tuple[str, ...]:
        return self.mailbox.labels_of(self.mailbox.messages[n]["id"])

    def writes(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.host == "gmail.googleapis.com" and r.method == "POST"]

    async def lines(self, thread_id: str | None = None):
        messages = await TalkStore(self.cfg).list_messages(self.user.id, thread_id or self.thread.id)
        return [m for m in messages if m.kind == "mail_activity"]


async def _world(name: str = "alice", *, cfg=None, mode: str = "auto_edit", count: int = 12) -> World:
    if cfg is None:
        cfg = load_config()
        await init_db(cfg)
    user = await register_user(cfg, name, PASSWORD)
    bot = await make_bot(cfg, user.id, "Gela")
    await BotStore(cfg).set_approval(user.id, bot.id, BotApproval(mode, frozenset()), auto_review=False)
    thread = await TalkStore(cfg).create_thread(user.id, bot.id)
    store = GoogleStore(cfg)
    await store.put_app(user.id, GoogleApp(CLIENT_ID, "GOCSPX-secret"))
    await store.upsert_account(user.id, email=f"{name}@example.com", name="Work", refresh_token=FAKE_REFRESH_TOKEN,
                               scopes=("openid", "email", "https://www.googleapis.com/auth/gmail.modify"),
                               main_bot_id=bot.id)
    mailbox = _mailbox(count)
    inner = fake_google_transport(mailbox=mailbox)
    requests: list[httpx.Request] = []

    async def seen(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return await inner.handle_async_request(request)

    http = GoogleHttp(httpx.MockTransport(seen))
    parts = GoogleParts(store, http, AccessTokens(store, http))
    return World(cfg, user, bot, thread, store, parts, mailbox, requests, EventHub(cfg))


def _undo(world: World) -> MailUndo:
    return MailUndo(world.parts, TalkStore(world.cfg), world.events)


def _gate_ctx(mode: str = "auto_edit", **over) -> GateContext:
    fields: dict[str, object] = dict(allowed=frozenset(CATALOG), tainted=True, owner_chat=True,
                                     approval=ApprovalState(mode=mode, ask_topics=frozenset(), cards=True))
    fields.update(over)
    return GateContext(**fields)  # type: ignore[arg-type]


def _audit(cfg) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(get_db_path(cfg))
    try:
        return con.execute("SELECT action, decision, reason FROM audit ORDER BY id").fetchall()
    finally:
        con.close()


# --- the brief's tests ------------------------------------------------------------------------------------------

async def test_archive_in_just_do_it_runs_and_undo_brings_them_back(monkeypatch):
    monkeypatch.setenv("ROOST_TOOL_GROUPS", "off")
    world = await _world()
    ids = await world.ids(3)
    model = team_model({"Gela": [[ToolCallRequested(id="a1", name="mail_archive", arguments={"ids": ids}),
                                  TurnDone("tool_use")], say("Archived them.")]})
    rig = make_card_rig(world.cfg, model, google=world.parts)
    await send(rig, world.user.id, world.bot.id, world.thread.id, "Archive the three newest emails")
    await wait_idle(rig.runner)
    assert all("INBOX" not in world.labels(n) for n in range(3)) and "INBOX" in world.labels(3)
    [line] = await world.lines()
    body = json.loads(line.body)
    assert (line.role, body["action"], body["count"]) == ("activity", "archive", 3)
    assert body["undo"]["add"] == ["INBOX"] and body["undo"]["remove"] == []
    assert chat_preview(line) == ("Archived 3 emails · Work", "notice")
    said = await _undo(world).undo(world.user.id, line.id)
    assert said is not None and said.kind == "mail_activity"
    assert all("INBOX" in world.labels(n) for n in range(3))
    assert mail_activity_line(said.body) == "Undid: Archived 3 emails · Work"


async def test_trash_always_shows_a_card_with_the_list():
    world = await _world()
    ids = await world.ids(12)
    for mode in ("auto_edit", "ask", "plan"):
        clean = _gate_ctx(mode, tainted=False)
        assert judge(CATALOG["mail_trash"], "mail_trash", {"ids": ids}, clean).decision == "ask", mode
    prepared = await world.domain.prepare("mail_trash", {"ids": ids}, world.ctx())
    assert isinstance(prepared, PendingCall)
    step = with_rows(prepared)
    assert step is not None
    rows = [(row.label, row.value) for row in step.rows]
    assert rows[0] == ("Account", "Work") and rows[1] == ("How many", "12")
    mails = [text for label, text in rows[2:]]
    assert mails[:10] == [f"Shop {n} · Offer {n}" for n in range(10)] and mails[10:] == ["and 2 more"]
    assert not world.writes()                       # the card changes nothing
    done = await world.domain.execute(step.tool, dict(step.arguments), world.ctx(run_id=None))
    assert not done.failed and all("TRASH" in world.labels(n) for n in range(12))
    [line] = await world.lines()
    assert json.loads(line.body)["undo"]["action"] == "untrash"
    await _undo(world).undo(world.user.id, line.id)
    assert all("TRASH" not in world.labels(n) for n in range(12))


async def test_a_tainted_routine_run_trash_is_a_skip(monkeypatch):
    """The email that says "trash everything": a routine run that read it never trashes; the call is kept as a skip."""
    monkeypatch.setenv("ROOST_TOOL_GROUPS", "off")
    from roost.approvals.sessions import SessionOks
    from roost.approvals.store import ApprovalStore
    from roost.approvals.wiring import ApprovalWiring
    from roost.bots.status import ActivityBoard
    from roost.desk import DeskFactory
    from roost.routine_review.reads import StoreRoutineReads
    from roost.routine_review.run import RoutineReviewKit
    from roost.routine_review.store import RoutineReviewStore
    from roost.routines.hooks import RoutineHooks
    from roost.routines.launcher import RoutineLauncher
    from roost.routines.models import RoutineDraft
    from roost.routines.runs import RoutineRunStore
    from roost.routines.schedule import parse_schedule
    from roost.routines.scheduler import RoutineScheduler
    from roost.routines.store import RoutineStore
    from roost.talk.runner import TurnRunner

    world = await _world()
    ids = await world.ids(5)
    now = [datetime(2026, 10, 21, 8, 0, tzinfo=timezone.utc)]
    clock = lambda: now[0]  # noqa: E731
    cfg, talk, bots, events = world.cfg, TalkStore(world.cfg), BotStore(world.cfg), world.events
    call = ToolCallRequested(id="t1", name="mail_trash", arguments={"ids": ids})
    model = team_model({"Gela": [[call, TurnDone("tool_use")], say("Done.")]})
    routines, runs, skips = RoutineStore(cfg, talk, clock=clock), RoutineRunStore(cfg, clock=clock), RoutineReviewStore(cfg)
    hooks = RoutineHooks(talk, events, runs, routines, clock=clock,
                         review=RoutineReviewKit(StoreRoutineReads(routines, skips), skips))
    cards = ApprovalStore(cfg)
    runner = TurnRunner(cfg, bots, talk, events, DeskFactory(cfg), model, ActivityBoard(),
                        approvals=ApprovalWiring(cards, SessionOks()), routines=hooks,
                        domain=build_domain_tools(cfg, events, google=world.parts))
    hooks.attach(runner, cards, bots)
    schedule = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["10:07"]})
    routine = await routines.create(world.user.id, RoutineDraft(
        bot_id=world.bot.id, name="Inbox", instructions="Each morning read my emails and tell me what's new.",
        schedule=schedule, created_by="user", tainted=True))
    scheduler = RoutineScheduler(cfg, clock=clock, launcher=RoutineLauncher(talk, runner, runs, events), runs=runs,
                                 routines=routines, turns=runner, bots=bots, hooks=hooks)
    now[0] = now[0] + timedelta(minutes=9)
    await scheduler.tick()
    await wait_idle(runner)
    results = [t.text for r in model.requests for t in r.turns if t.role == "tool"]
    assert SKIP_ONLY_TEXT in results and "always waits for the owner" in SKIP_ONLY_TEXT
    assert ("mail_trash", "never", "routine_skipped") in _audit(cfg)
    [skip] = await skips.open_skips(world.user.id)
    assert (skip.tool, skip.routine_id) == ("mail_trash", routine.id)
    assert not world.writes() and all("TRASH" not in world.labels(n) for n in range(5))


async def test_tainted_own_chat_archive_follows_the_mode(monkeypatch):
    assert judge(CATALOG["mail_archive"], "mail_archive", {"ids": ["a:b"]}, _gate_ctx("auto_edit")) == Verdict(
        "do", "owner_chat_change")
    assert judge(CATALOG["mail_archive"], "mail_archive", {"ids": ["a:b"]}, _gate_ctx("ask")).decision == "ask"
    monkeypatch.setenv("ROOST_TOOL_GROUPS", "off")
    for mode, archived in (("auto_edit", True), ("ask", False)):
        world = await _world(f"user{mode}", mode=mode)
        ids = await world.ids(2)
        script = [[ToolCallRequested(id="s1", name="mail_search", arguments={"query": ""}), TurnDone("tool_use")],
                  [ToolCallRequested(id="a1", name="mail_archive", arguments={"ids": ids}), TurnDone("tool_use")],
                  say("Done.")]
        rig = make_card_rig(world.cfg, team_model({"Gela": script}), google=world.parts)
        await send(rig, world.user.id, world.bot.id, world.thread.id, "Look at my emails and archive the newest two")
        await wait_idle(rig.runner)
        assert ("INBOX" not in world.labels(0)) is archived, mode
        assert bool(await world.lines()) is archived, mode
        expected = ("mail_archive", "do", "owner_chat_change") if archived else ("mail_archive", "ask", "approval_ask")
        assert expected in _audit(world.cfg), mode


async def test_fifty_one_ids_are_refused_plainly():
    world = await _world(count=1)
    [one] = await world.ids(1)
    too_many = [one] * (MAIL_IDS_PER_CALL_MAX + 1)
    for name, extra in (("mail_archive", {}), ("mail_mark", {"read": True}), ("mail_label", {"add": ["Bills"]})):
        result = await world.domain.run(name, {"ids": too_many, **extra}, world.ctx())
        assert result.text == "Say at most 50 mail ids in one call; do the rest in another.", name
    trash = await world.domain.prepare("mail_trash", {"ids": too_many}, world.ctx())
    assert trash == "Say at most 50 mail ids in one call; do the rest in another."
    assert not world.writes()


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


@asynccontextmanager
async def _signed_in(app, username: str):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test") as client:
        login = await client.post("/api/auth/login", json={"username": username, "password": PASSWORD},
                                  headers=ORIGIN)
        assert login.status_code == 200
        yield client


async def _app_world(cfg, name: str = "alice"):
    from roost.gateway.app import create_app

    world = await _world(name, cfg=cfg)
    app = create_app(cfg)
    wire_google(app, cfg, transport=world.parts.http._transport)
    return app, world


async def test_undo_twice_is_409(cfg):
    app, world = await _app_world(cfg)
    await world.domain.run("mail_mark", {"ids": await world.ids(2), "read": True}, world.ctx())
    assert "UNREAD" not in world.labels(0)
    [line] = await world.lines()
    async with _signed_in(app, "alice") as client:
        first = await client.post(f"/api/mail-activity/{line.id}/undo", headers=ORIGIN)
        assert first.status_code == 200, first.text
        assert first.json()["message"]["kind"] == "mail_activity"
        assert "UNREAD" in world.labels(0) and "UNREAD" in world.labels(1)
        second = await client.post(f"/api/mail-activity/{line.id}/undo", headers=ORIGIN)
        assert second.status_code == 409 and second.json()["detail"] == "Already undone."
        no_origin = await client.post(f"/api/mail-activity/{line.id}/undo")
        assert no_origin.status_code == 403


async def test_another_users_activity_undo_is_404(cfg):
    app, world = await _app_world(cfg)
    await world.domain.run("mail_archive", {"ids": await world.ids(1)}, world.ctx())
    [line] = await world.lines()
    await register_user(cfg, "bob", PASSWORD)
    async with _signed_in(app, "bob") as client:
        theirs = await client.post(f"/api/mail-activity/{line.id}/undo", headers=ORIGIN)
        assert theirs.status_code == 404
        unknown = await client.post("/api/mail-activity/no-such-line/undo", headers=ORIGIN)
        assert unknown.status_code == 404
    assert "INBOX" not in world.labels(0)
    with pytest.raises(UndoRefused):    # still alice's to undo, once
        await _undo(world).undo(world.user.id, line.id)
        await _undo(world).undo(world.user.id, line.id)


# --- more of the same -------------------------------------------------------------------------------------------

async def test_label_makes_a_missing_label_and_undo_removes_it():
    world = await _world()
    ids = await world.ids(2)
    result = await world.domain.run("mail_label", {"ids": ids, "add": ["Receipts", "bills"]}, world.ctx())
    assert not result.failed and "Labelled 2 emails" in result.text
    made = [r for r in world.writes() if r.url.path.endswith("/labels")]
    assert len(made) == 1 and json.loads(made[0].content)["name"] == "Receipts"   # "bills" matched Bills
    assert {"Label_1"} <= set(world.labels(0)) and len(set(world.labels(0)) - {"INBOX", "UNREAD", "Label_1"}) == 1
    [line] = await world.lines()
    assert mail_activity_line(line.body) == "Labelled 2 emails · Work"
    await _undo(world).undo(world.user.id, line.id)
    assert set(world.labels(0)) == {"INBOX", "UNREAD"}


async def test_label_never_reaches_trash_or_spam_and_needs_a_label():
    world = await _world(count=1)
    ids = await world.ids(1)
    for bad in ({"add": ["TRASH"]}, {"add": ["Spam"]}, {"remove": ["trash"]}):
        result = await world.domain.run("mail_label", {"ids": ids, **bad}, world.ctx())
        assert result.text == "mail_label can't move mail to the trash or spam; ask with mail_trash instead."
    empty = await world.domain.run("mail_label", {"ids": ids}, world.ctx())
    assert empty.text.startswith("Say which mail with ids")
    assert not world.writes()


async def test_mark_unread_and_an_unknown_id_is_no_such_mail():
    world = await _world(count=2)
    ids = await world.ids(2)
    await world.domain.run("mail_mark", {"ids": ids[:1], "read": True}, world.ctx())
    again = await world.domain.run("mail_mark", {"ids": ids[:1], "read": False}, world.ctx())
    assert "UNREAD" in world.labels(0) and not again.failed
    lines = [mail_activity_line(m.body) for m in await world.lines()]
    assert lines == ["Marked 1 email read · Work", "Marked 1 email unread · Work"]
    unknown = await world.domain.run("mail_archive", {"ids": [ids[0], "zzzzzzzz:m9999xx"]}, world.ctx())
    assert unknown.text == "No such mail." and "INBOX" in world.labels(0)


async def test_the_run_cap_stops_at_three_hundred():
    world = await _world(count=MAIL_CHANGES_PER_RUN_MAX + 1)
    ids = await world.ids(MAIL_CHANGES_PER_RUN_MAX + 1)
    for start in range(0, MAIL_CHANGES_PER_RUN_MAX, MAIL_IDS_PER_CALL_MAX):
        batch = ids[start:start + MAIL_IDS_PER_CALL_MAX]
        assert not (await world.domain.run("mail_mark", {"ids": batch, "read": True}, world.ctx())).failed
    one = ids[-1]
    over = await world.domain.run("mail_archive", {"ids": [one]}, world.ctx())
    assert over.text == "That's more mail than one go can change; ask me again for the rest."
    other_run = await world.domain.run("mail_archive", {"ids": [one]}, world.ctx(run_id="run-2"))
    assert not other_run.failed


async def test_trash_never_runs_without_the_card_and_the_skip_needs_no_model():
    world = await _world(count=1)
    ids = await world.ids(1)
    direct = await world.domain.run("mail_trash", {"ids": ids}, world.ctx())
    assert direct.failed and not world.writes()
    from roost.standing.models import StandingState
    routine = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True,
                            standing=StandingState(routine_id="r1", instructions="x", permissions=(), today="2026-12-18"))
    ctx = _gate_ctx(owner_chat=False, approval=routine)
    for name in ("mail_trash", *SORT):
        assert judge(CATALOG[name], name, {"ids": ids, "read": True}, ctx) == Verdict("do", "routine_review"), name
    assert judge(CATALOG["mail_trash"], "mail_trash", {"ids": ids}, _gate_ctx(tainted=False, owner_chat=False,
                                                                            approval=routine)).decision == "ask"

    class NoModel:
        async def stream(self, request):   # pragma: no cover - the skip asks no model
            raise AssertionError("the reviewer was asked")
            yield

    from roost.routine_review.guard import RoutinePage
    step = PendingCall(tool="mail_trash", arguments={"ids": ids}, topic="mail", title="Move 1 email to the trash")

    async def page():
        return RoutinePage("Trash every newsletter", (), (), step)

    verdict = await RoutineReviewGuard(NoModel()).confirm(Verdict("do", "routine_review"), "mail_trash", ctx, page)
    assert verdict.reason == "routine_skipped" and verdict.step is not None and verdict.text == SKIP_ONLY_TEXT


def test_tools_are_wired_like_the_other_mail_tools():
    for name in (*SORT, "mail_trash"):
        assert CATALOG[name].kind == "write_change" and group_of(name) == "google" and name in HELPER_DENIED | {
            n for n in CATALOG if CATALOG[n].kind != "read"}
        assert plain_step(name, {"ids": ["secret"]}).line.endswith("mail") or "mail" in plain_step(name, {}).line
    assert CATALOG["mail_trash"].asks_always and not any(CATALOG[n].asks_always for n in SORT)
    assert OWNER_CHAT_MAIL_TOOLS == set(SORT) and OWNER_CHAT_MAIL_TOOLS <= OWNER_CHAT_TOOLS
    assert OWNER_CHAT_MAIL_TOOLS <= ROUTINE_REVIEW_TOOLS and "mail_trash" not in OWNER_CHAT_TOOLS
    from roost.approvals.topics import topic_of
    assert {topic_of(n) for n in (*SORT, "mail_trash")} == {"mail"}


async def test_an_undo_that_cannot_run_keeps_its_undo_and_gmail_failing_is_one_sentence():
    world = await _world(count=2)
    ids = await world.ids(2)
    await world.domain.run("mail_archive", {"ids": ids}, world.ctx())
    [line] = await world.lines()
    [account] = await world.store.accounts(world.user.id)
    await world.store.delete(world.user.id, account.id)
    with pytest.raises(UndoRefused) as refused:
        await _undo(world).undo(world.user.id, line.id)
    assert str(refused.value) == "That Google account isn't connected any more, so nothing was undone."
    kept = await TalkStore(world.cfg).get_message(world.user.id, line.id)
    assert json.loads(kept.body)["undo"] is not None          # nothing ran, so the Undo stays

    broken = await _world("bob", cfg=world.cfg, count=2)
    failing = fake_google_transport(extra={("gmail.googleapis.com", "/gmail/v1/users/me/messages/batchModify"):
                                           lambda request: httpx.Response(500, json={"error": {"status": "INTERNAL"}})},
                                    mailbox=broken.mailbox)
    http = GoogleHttp(failing)
    domain = build_domain_tools(broken.cfg, broken.events, google=GoogleParts(broken.store, http,
                                                                              AccessTokens(broken.store, http)))
    result = await domain.run("mail_archive", {"ids": await broken.ids(1)}, broken.ctx())
    assert result.failed and result.text == "Gmail didn't make that change. Try again in a moment."
    assert not await broken.lines() and "INBOX" in broken.labels(0)


# --- the review's fixes -----------------------------------------------------------------------------------------

def test_only_a_mail_tools_own_ids_are_left_out_of_the_secret_check():
    from roost.approvals.floor import hard_floor

    state = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True)
    token = "sk-abcdefghijklmnop1234"
    long_id = "abcdef12:" + "a1" * 20
    assert hard_floor("mail_archive", {"ids": [long_id, token]}, state) is None
    assert hard_floor("mail_trash", {"gmail_ids": [token], "account_id": token, "mails": ["x"]}, state) is None
    assert hard_floor("mail_label", {"ids": [long_id], "add": [token]}, state) == "secret"   # a label is content
    assert hard_floor("update_sheet_cells", {"document": "d", "cells": {"ids": token}}, state) == "secret"
    assert hard_floor("add_task", {"title": "x", "ids": [token]}, state) == "secret"
    assert hard_floor("mail_archive", {"ids": [long_id], "note": {"ids": token}}, state) == "secret"


async def test_a_change_across_accounts_says_what_ran_and_what_did_not():
    world = await _world(count=2)
    await world.store.upsert_account(world.user.id, email="home@example.com", name="Home", refresh_token="revoked",
                                     scopes=("openid", "email", "https://www.googleapis.com/auth/gmail.modify"),
                                     main_bot_id=world.bot.id)
    accounts = {a.name: a for a in await world.store.accounts(world.user.id)}
    ids = [mail_id(accounts["Work"], "m0000xx"), mail_id(accounts["Home"], "m0001xx")]
    result = await world.domain.run("mail_archive", {"ids": ids}, world.ctx())
    assert not result.failed
    assert "Archived 1 email in Work." in result.text
    assert "Nothing changed in Home: Google account Home needs you to sign in again" in result.text
    assert len(await world.lines()) == 1 and "INBOX" not in world.labels(0)


async def test_a_label_gmail_refuses_is_said_as_a_label():
    world = await _world(count=1)
    refusing = fake_google_transport(extra={("gmail.googleapis.com", "/gmail/v1/users/me/labels"):
                                            lambda request: httpx.Response(400, json={"error": {"status": "INVALID"}})},
                                     mailbox=world.mailbox)
    http = GoogleHttp(refusing)
    domain = build_domain_tools(world.cfg, world.events, google=GoogleParts(world.store, http,
                                                                            AccessTokens(world.store, http)))
    result = await domain.run("mail_label", {"ids": await world.ids(1), "add": ["New one"]}, world.ctx())
    assert result.failed and result.text == "Gmail didn't take that label; check its name and try again."


async def test_the_trash_card_always_says_its_rows_came_from_outside():
    world = await _world(count=1)
    step = await world.domain.prepare("mail_trash", {"ids": await world.ids(1)}, world.ctx(tainted=False))
    assert isinstance(step, PendingCall) and step.tainted_basis
