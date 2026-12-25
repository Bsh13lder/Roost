"""``upload_picture`` asks only when it must (owner, 2026-12-06, after four photos sent with "here is photos" asked
again and again): in a run of your own chat the owner-chat reviewer judges it against your newest own words, and
one OK (your Yes on its card, or the reviewer's ``fits``) covers the rest of your photos on that site for the rest of
that run. A routine, a handoff or room, Ask me first, Show me a plan, the browsing "ask first" switch and
``ROOST_OWNER_CHAT_REVIEWER=off`` keep today's card (or its "needs your OK"). No real model, no Docker."""

from __future__ import annotations

import io
from dataclasses import replace
from types import SimpleNamespace
from typing import AsyncIterator

import pytest
from PIL import Image

from roost.approvals.models import ApprovalState, CardState, PendingCall
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.approvals.upload_hosts import approved_upload_hosts
from roost.auto_review.constants import AUTO_REVIEW_MARK
from roost.computer_use.picture_upload import (
    CARD_DETAIL, CARD_TITLE, UPLOAD_TOOL, UPLOADED_LINE, UPLOADED_TEXT,
)
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, TurnDone
from roost.media.process import CleanPicture
from roost.media.store import ChatMediaStore
from roost.owner_review.constants import OWNER_REVIEWER_ENV
from roost.owner_review.guard import OwnerReviewGuard
from roost.owner_review.rules import OWNER_REVIEW_TOOLS, may_owner_review
from roost.standing.models import StandingState
from roost.talk.gate import Gate, GateContext
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.work.models import WorkKind
from cu_run_helpers import make_cu_rig, run_step, step

HOST = "upwork.com"
URL = f"https://www.{HOST}/freelancers/settings/portfolio"
FILE_BOX = fake_target("field", "Upload image", 100, 200, tag="input", input_type="file", editable=False)
_PAGE = script([("form", FakeScreenState(url=URL, title="Portfolio", text="Add a portfolio item",
                                         targets=(FILE_BOX,)))])


class Answer:
    """The reviewer's model: always the same one word; counts its calls."""

    def __init__(self, word: str) -> None:
        self.word = word
        self.calls = 0

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.calls += 1
        yield TextDelta(self.word)
        yield TurnDone("end_turn")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _jpeg(colour: str) -> CleanPicture:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), colour).save(out, "JPEG")
    return CleanPicture(out.getvalue(), 300, 200)


async def _rig(cfg, word: str = "fits", *, pictures: int = 4):
    rig = await make_cu_rig(cfg, f"Add my photos to my portfolio on www.{HOST}", screen=_PAGE)
    sent = await TalkStore(cfg).add_message(rig.user_id, rig.thread_id, "user", "here is photos")
    store = ChatMediaStore(cfg)
    for colour in ("red", "blue", "green", "white")[:pictures]:
        await store.add(rig.user_id, rig.thread_id, _jpeg(colour), source="you", message_id=sent.id)
    worker = Answer(word)
    return replace(rig, gate=Gate(cfg, owner_review=OwnerReviewGuard(worker))), worker


def _ctx(mode: str = "auto_edit", *, owner_chat: bool = True, cards: bool = True, hosts: frozenset[str] = frozenset(),
         standing: StandingState | None = None, ask_topics: frozenset = frozenset()) -> GateContext:
    state = ApprovalState(mode, ask_topics, cards, standing=standing, upload_hosts=hosts)  # type: ignore[arg-type]
    return GateContext(allowed=frozenset(CATALOG), tainted=True, approval=state, owner_chat=owner_chat)


async def _upload(rig, context: GateContext, *pictures: int):
    cu = rig.computer()
    await step(cu, "look")
    outcomes = []
    for n in pictures:
        outcomes.append(await step(cu, UPLOAD_TOOL, context, index=1, picture=n))
    return outcomes


def test_the_reviewer_may_judge_an_upload_in_your_own_chat_only():
    assert UPLOAD_TOOL in OWNER_REVIEW_TOOLS
    assert may_owner_review(UPLOAD_TOOL, _ctx(), floor=None)
    assert not may_owner_review(UPLOAD_TOOL, _ctx(owner_chat=False), floor=None)
    assert not may_owner_review(UPLOAD_TOOL, _ctx("ask"), floor=None)
    assert not may_owner_review(UPLOAD_TOOL, _ctx("plan"), floor=None)
    assert not may_owner_review(UPLOAD_TOOL, _ctx(ask_topics=frozenset({"browsing"})), floor=None)


async def test_your_own_chat_and_a_fits_uploads_at_once_marked_auto_checked(cfg):
    rig, worker = await _rig(cfg, "fits")
    (outcome,) = await _upload(rig, _ctx(), 2)
    assert outcome.parked is None and outcome.text == UPLOADED_TEXT.format(host=HOST)
    assert [node for node, _, _ in rig.page.put_files] == [FILE_BOX.node_id] and worker.calls == 1
    assert f"{UPLOADED_LINE.format(host=HOST)} {AUTO_REVIEW_MARK}" in rig.lines


async def test_one_fits_covers_every_photo_on_that_site_for_the_run(cfg):
    rig, worker = await _rig(cfg, "fits")
    outcomes = await _upload(rig, _ctx(), 1, 2, 3, 4)            # more than OWNER_REVIEW_PER_RUN_MAX
    assert all(o.parked is None for o in outcomes) and len(rig.page.put_files) == 4
    assert worker.calls == 1                                      # one review for the set


async def test_a_new_run_asks_again(cfg):
    rig, worker = await _rig(cfg, "fits")
    await _upload(rig, _ctx(), 1)
    await _upload(rig, _ctx(), 2)                                 # a fresh ComputerUse: a fresh run
    assert worker.calls == 2


async def test_your_own_chat_and_anything_but_fits_shows_the_card(cfg):
    rig, worker = await _rig(cfg, "ask")
    (outcome,) = await _upload(rig, _ctx(), 2)
    card = outcome.parked
    assert card is not None and card.tool == UPLOAD_TOOL and worker.calls == 1
    assert card.title == CARD_TITLE.format(host=HOST) == f"Upload your photos to {HOST}?"
    assert card.detail == CARD_DETAIL.format(host=HOST)
    assert "covers the photos you sent in this chat" in card.detail and HOST in card.detail
    assert card.crop and rig.page.put_files == ()


async def test_the_reviewer_switched_off_shows_the_card(cfg, monkeypatch):
    monkeypatch.setenv(OWNER_REVIEWER_ENV, "off")
    rig, worker = await _rig(cfg, "fits")
    (outcome,) = await _upload(rig, _ctx(), 1)
    assert outcome.parked is not None and worker.calls == 0 and rig.page.put_files == ()


@pytest.mark.parametrize("mode", ["ask", "plan"])
async def test_ask_me_first_and_show_me_a_plan_keep_every_card(cfg, mode):
    rig, worker = await _rig(cfg, "fits")
    (outcome,) = await _upload(rig, _ctx(mode, hosts=frozenset({HOST})), 1)
    assert outcome.parked is not None and worker.calls == 0 and rig.page.put_files == ()
    assert outcome.parked.detail == ""                  # no promise the next photo won't ask


async def test_after_your_yes_the_next_photos_on_that_site_need_no_card(cfg):
    rig, worker = await _rig(cfg, "ask")
    outcomes = await _upload(rig, _ctx(hosts=frozenset({HOST})), 2, 3)
    assert all(o.parked is None for o in outcomes) and len(rig.page.put_files) == 2
    assert worker.calls == 0
    assert UPLOADED_LINE.format(host=HOST) in rig.lines and AUTO_REVIEW_MARK not in " ".join(rig.lines)


async def test_a_yes_for_another_site_does_not_cover_this_one(cfg):
    rig, worker = await _rig(cfg, "ask")
    (outcome,) = await _upload(rig, _ctx(hosts=frozenset({"other.example"})), 1)
    assert outcome.parked is not None and worker.calls == 1 and rig.page.put_files == ()


async def test_a_handoff_or_room_run_still_needs_your_ok(cfg):
    rig, worker = await _rig(cfg, "fits")
    (outcome,) = await _upload(rig, _ctx(owner_chat=False, cards=False, hosts=frozenset({HOST})), 1)
    assert outcome.parked is None and outcome.text == NEEDS_YOUR_OK_TEXT
    assert worker.calls == 0 and rig.page.put_files == ()


async def test_a_routine_run_keeps_its_card(cfg):
    rig, worker = await _rig(cfg, "fits")
    standing = StandingState("routine-1", "Post my photos", (), "2026-12-06")
    (outcome,) = await _upload(rig, _ctx(owner_chat=False, standing=standing, hosts=frozenset({HOST})), 1)
    assert outcome.parked is not None and outcome.parked.detail == ""
    assert worker.calls == 0 and rig.page.put_files == ()


async def test_through_the_tool_runner_your_own_chat_uploads_after_a_fits(cfg):
    rig, worker = await _rig(cfg, "fits")
    runner = rig.tool_runner(mode="auto_edit", user_started=True, tainted=False)
    await run_step(runner, "look")
    first = await run_step(runner, UPLOAD_TOOL, index=1, picture=1)
    runner.begin_step()
    second = await run_step(runner, UPLOAD_TOOL, index=1, picture=2)
    assert runner.parked is None and first == second == UPLOADED_TEXT.format(host=HOST)
    assert len(rig.page.put_files) == 2 and worker.calls == 1


# -- the hosts your Yes on an upload card covers in the run that carries on ----------------------------------------


def _card(state: CardState, tool: str = UPLOAD_TOOL, site: str = HOST):
    step_ = PendingCall(tool=tool, arguments={"site": site}, topic="browsing", title="")
    return SimpleNamespace(state=state, steps=(step_,))


class Cards:
    def __init__(self, by_item: dict) -> None:
        self.by_item = by_item

    async def card_for_answer(self, user_id: str, item_id: str):
        return self.by_item.get(item_id) if user_id == "u1" else None


def _item(item_id: str, kind: WorkKind = WorkKind.CARD_ANSWER):
    return SimpleNamespace(id=item_id, kind=kind)


async def test_your_yes_on_an_upload_card_covers_its_site_in_the_run_that_carries_on():
    cards = Cards({"a": _card(CardState.APPROVED), "b": _card(CardState.FAILED, site="x.example"),
                   "c": _card(CardState.DECLINED, site="no.example"), "d": _card(CardState.APPROVED, tool="click",
                                                                                 site="click.example"),
                   "e": _card(CardState.APPROVED, site="msg.example")})
    items = (_item("a"), _item("b"), _item("c"), _item("d"), _item("e", WorkKind.MESSAGE), _item("missing"))
    assert await approved_upload_hosts(cards, "u1", items) == frozenset({HOST, "x.example"})
    assert await approved_upload_hosts(cards, "someone-else", items) == frozenset()
    assert await approved_upload_hosts(None, "u1", items) == frozenset()


class Broken:
    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        raise RuntimeError("worker down")
        yield TurnDone("end_turn")   # pragma: no cover


async def test_a_reviewer_that_fails_shows_the_card(cfg):
    rig, _ = await _rig(cfg)
    rig = replace(rig, gate=Gate(cfg, owner_review=OwnerReviewGuard(Broken())))
    (outcome,) = await _upload(rig, _ctx(), 1)
    assert outcome.parked is not None and rig.page.put_files == ()


async def test_the_gate_never_reviews_an_upload_outside_your_own_chat(cfg):
    worker = Answer("fits")
    gate = Gate(cfg, owner_review=OwnerReviewGuard(worker))
    rig = await make_cu_rig(cfg, screen=_PAGE)
    verdict = await gate.review_owner_step(rig.user_id, rig.bot.id, UPLOAD_TOOL, {}, _ctx(owner_chat=False), None)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor") and worker.calls == 0
    no_card = await gate.review_owner_step(rig.user_id, rig.bot.id, UPLOAD_TOOL, {}, _ctx(cards=False), None)
    assert no_card.decision == "never" and no_card.text == NEEDS_YOUR_OK_TEXT


async def test_the_run_your_yes_starts_carries_the_upload_cards_site(cfg):
    """Through ``TurnRunner._with_approval`` and the real card store: the card_answer item of an approved upload card
    gives its run that site; any other item gives none."""
    from datetime import datetime, timezone
    from roost.approvals.models import ApprovalDraft
    from roost.approvals.sessions import SessionOks
    from roost.approvals.store import ApprovalStore
    from roost.approvals.wiring import ApprovalWiring
    from roost.bots.status import ActivityBoard
    from roost.bots.store import BotStore
    from roost.desk import DeskFactory
    from roost.events.hub import EventHub
    from roost.llm.scripted import ScriptedModel
    from roost.talk.runner import TurnRunner
    from roost.talk.turn import RunInputs
    from roost.work.models import ORIGIN_YOU, WorkItem, WorkState

    rig = await make_cu_rig(cfg, screen=_PAGE)
    store = ApprovalStore(cfg)
    upload = PendingCall(tool=UPLOAD_TOOL, arguments={"site": HOST}, topic="browsing", title="t")
    card = await store.open(rig.user_id, ApprovalDraft(rig.bot.id, rig.thread_id, None, "ask", (upload,), "r", True))
    await store.close(rig.user_id, card.id, CardState.APPROVED, answer_item_id="answer-1")
    runner = TurnRunner(cfg, BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg), ScriptedModel(),
                        ActivityBoard(), approvals=ApprovalWiring(store, SessionOks()))
    now = datetime.now(timezone.utc).isoformat()

    async def hosts(item_id: str, kind: WorkKind) -> frozenset[str]:
        item = WorkItem(id=item_id, user_id=rig.user_id, bot_id=rig.bot.id, thread_id=rig.thread_id, kind=kind,
                        origin=ORIGIN_YOU, body="go", tainted=False, depth=0, parent_item_id=None, message_id=None,
                        state=WorkState.CLAIMED, run_id=None, inflight=None, result=None, result_tainted=False,
                        created_at=now, updated_at=now)
        inputs = await runner._with_approval(rig.user_id, rig.bot, RunInputs(items=(item,)))
        assert inputs.approval is not None
        return inputs.approval.upload_hosts

    assert await hosts("answer-1", WorkKind.CARD_ANSWER) == frozenset({HOST})
    assert await hosts("other", WorkKind.CARD_ANSWER) == frozenset()
    assert await hosts("answer-1", WorkKind.MESSAGE) == frozenset()
