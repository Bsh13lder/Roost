"""Buy on your word, task 3: the Purchase card (the amount Roost read and its Up to) and the allowance your Allow
carries into the run that continues (docs/plans/2026-12-10-roost-buy-on-your-word-design.md, builder checks 1, 3)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from approval_helpers import ORIGIN
from cu_run_helpers import AVATAR, SHOP, YOUR_MESSAGE
from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import (
    ApprovalCard, ApprovalDraft, ApprovalState, BadAnswer, CardState, PendingCall, approval_card_out,
)
from roost.approvals.rows import with_rows
from roost.approvals.service import ApprovalService
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.bots.models import BotDraft, BotPatch
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.computer_use.commit_words import commit_class
from roost.computer_use.models import ActResolution, Box, PageTarget, resolution_to_json
from roost.computer_use.reruns import ScreenReruns
from roost.computer_use.runner import CHANGED_TEXT
from roost.computer_use.session import ComputerUseLease
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.desk.control import ControlLock
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.events.hub import EventHub
from roost.gateway.app import create_app
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.llm.types import ToolCallRequested, TurnDone
from roost.purchases.allowances import PurchaseAllowance, approved_purchases
from roost.purchases.card import PurchaseOut, checked_up_to, is_purchase_card
from roost.purchases.constants import SPEND_LIMIT_DEFAULT, UP_TO_MAX_TIMES
from roost.purchases.limit_store import SpendLimitStore
from roost.talk.domain_tools import build_domain_tools
from roost.talk.gate import Gate
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from roost.talk.turn import RunInputs
from roost.work.models import ORIGIN_YOU, WorkDraft, WorkItem, WorkKind, WorkState
from team_helpers import RecordingModel, make_bot, say, wait_idle

PASSWORD = "pw-123456"
HOST = "www.upwork.com"


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


# -- cards built by hand (pure) -----------------------------------------------------------------------------------

def _target(text: str, **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=7, kind="button", text=text, tag="button", input_type="", box=Box(100, 200, 80, 30), form_method="",
        form_submit_text="", is_form_submit=False, link_host="", in_dialog="", in_consent=False,
        cross_origin_frame=False, editable=False, secret_field=False, searchish=False, expands=False)
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _click(text: str, **over: object) -> ActResolution:
    target = _target(text, **over)
    return ActResolution(tool="click", url=f"https://{HOST}/buy", host=HOST, target=target,
                         point=target.box.center(), covered_by="", nav_host="", commit=commit_class(target))


def _step(act: ActResolution) -> PendingCall:
    step = with_rows(PendingCall(tool="click", arguments={"expect": "bought"}, topic=None, title="Buy",
                                 floor="commit_click", act=resolution_to_json(act)))
    assert step is not None
    return step


def _card(act: ActResolution, **over: object) -> ApprovalCard:
    card = ApprovalCard(id="c1", user_id="u1", bot_id="b", thread_id="t", work_item_id=None, kind="ask",
                        state=CardState.OPEN, steps=(_step(act),), request="", tainted=False, session_offer=False,
                        answer_item_id=None, created_at="2026-12-10T10:00:00Z", closed_at=None)
    return replace(card, **over)  # type: ignore[arg-type]


_BUY_60 = _click("Buy now", money="currency", money_amount="$60")
_BUY_UNREAD = _click("Buy now")
_PAY = _click("Continue", money="card", form_method="post", is_form_submit=True)
_SEND = _click("Send")


def test_purchase_card_out_has_host_amount_and_default_up_to():
    out = approval_card_out(_card(_BUY_60))
    assert out.purchase == PurchaseOut(host=HOST, amount="$60", up_to=60.0) and not out.pay
    own = approval_card_out(_card(_click("Buy for 1.234,56 €", money="currency", money_amount="1.234,56 €|9 €")))
    assert own.purchase == PurchaseOut(host=HOST, amount="1.234,56 €", up_to=1234.56)
    unread = approval_card_out(_card(_BUY_UNREAD))
    assert unread.purchase == PurchaseOut(host=HOST, amount="", up_to=None)
    assert approval_card_out(_card(_BUY_60, purchase_up_to=120.0)).purchase.up_to == 120.0   # what you allowed
    assert approval_card_out(_card(_SEND)).purchase is None
    assert approval_card_out(_card(_SEND)).model_dump()["purchase"] is None      # additive on the wire


def test_up_to_is_offered_only_on_a_card_that_can_carry_an_allowance():
    """``carries``: a routine skip shown as a card runs only as ``skip_done``, so its Allow carries nothing."""
    assert approval_card_out(_card(_BUY_60)).purchase.carries is True
    assert approval_card_out(_card(_BUY_UNREAD)).purchase.carries is True       # Up to is still offered (limit 0)
    assert approval_card_out(_card(_BUY_60, from_skip=True)).purchase.carries is False


async def test_a_routine_run_log_card_offers_no_up_to(cfg):
    """A routine's run never buys on an allowance: its Purchase card (list, one card, the answer) says so."""
    from roost.routines.models import RoutineDraft
    from roost.routines.schedule import parse_schedule
    from roost.routines.store import RoutineStore

    alice = await register_user(cfg, "alice", PASSWORD)
    bot = await make_bot(cfg, alice.id, "Scout")
    routine = await RoutineStore(cfg, TalkStore(cfg)).create(alice.id, RoutineDraft(
        bot_id=bot.id, name="Restock", instructions="Buy the mug.", created_by="user",
        schedule=parse_schedule({"kind": "times", "days": [1], "times": ["09:00"]})))
    in_log = await ApprovalStore(cfg).open(alice.id, ApprovalDraft(
        bot_id=bot.id, thread_id=routine.thread_id, work_item_id=None, kind="ask", steps=(_step(_BUY_60),),
        request="", tainted=True))
    in_chat = await _stored(cfg, alice.id, (await make_bot(cfg, alice.id, "Gela")).id, _step(_BUY_60))
    app = create_app(cfg)
    async with _signed_in(app, "alice") as client:
        listed = {card["id"]: card for card in (await client.get("/api/approvals")).json()}
        assert listed[in_log.id]["purchase"]["carries"] is False and listed[in_log.id]["routine_id"] == routine.id
        assert listed[in_chat.id]["purchase"]["carries"] is True and listed[in_chat.id]["routine_id"] is None
        one = (await client.get(f"/api/approvals/{in_log.id}")).json()
        assert one["purchase"]["carries"] is False and one["routine_id"] == routine.id
        assert (await client.get(f"/api/approvals/{in_chat.id}")).json()["purchase"]["carries"] is True
        answered = (await _answer(client, in_log.id, answer="no")).json()
        assert answered["purchase"]["carries"] is False


def test_pay_card_is_not_a_purchase_card():
    pay = _card(_PAY)
    assert approval_card_out(pay).pay and approval_card_out(pay).purchase is None and not is_purchase_card(pay)
    assert is_purchase_card(_card(_BUY_60)) and is_purchase_card(_card(_BUY_UNREAD))
    assert not is_purchase_card(_card(_BUY_60, kind="plan"))
    assert not is_purchase_card(_card(_BUY_60, steps=(_step(_BUY_60), _step(_BUY_60))))
    typed = replace(_step(_BUY_60), tool="add_task", act=None)
    assert not is_purchase_card(_card(_BUY_60, steps=(typed,)))
    broken = replace(_step(_BUY_60), act={"nonsense": 1})
    assert not is_purchase_card(_card(_BUY_60, steps=(broken,)))


def test_up_to_is_checked_against_the_amount_and_the_limit():
    card = _card(_BUY_60)
    assert checked_up_to(card, 60, 50.0) == 60.0 and checked_up_to(card, 6000.0, 50.0) == 6000.0
    assert checked_up_to(card, 6000.0, 0.0) == 6000.0           # a limit of 0: at most 100 x the amount read
    for bad, limit in ((59.99, 50.0), (6000.01, 50.0), (6000.01, 0.0), (float("nan"), 50.0), (float("inf"), 50.0),
                       (True, 50.0)):
        with pytest.raises(BadAnswer):
            checked_up_to(card, bad, limit)
    unread = _card(_BUY_UNREAD)
    assert checked_up_to(unread, 30.0, 50.0) == 30.0 and checked_up_to(unread, 100.0, 0.0) == 100.0
    for bad, limit in ((0.0, 50.0), (-1.0, 50.0), (UP_TO_MAX_TIMES * 50.0 + 1, 50.0), (100.01, 0.0)):
        with pytest.raises(BadAnswer):
            checked_up_to(unread, bad, limit)
    with pytest.raises(BadAnswer):
        checked_up_to(_card(_SEND), 60.0, 50.0)


# -- the answer route ---------------------------------------------------------------------------------------------

@asynccontextmanager
async def _signed_in(app, username: str):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://roost.test") as client:
        login = await client.post("/api/auth/login", json={"username": username, "password": PASSWORD}, headers=ORIGIN)
        assert login.status_code == 200
        try:
            yield client
        finally:
            await wait_idle(app.state.turns, timeout=8)


async def _stored(cfg, user_id: str, bot_id: str, step: PendingCall) -> ApprovalCard:
    thread = await TalkStore(cfg).create_thread(user_id, bot_id)
    return await ApprovalStore(cfg).open(user_id, ApprovalDraft(
        bot_id=bot_id, thread_id=thread.id, work_item_id=None, kind="ask", steps=(step,), request="buy it",
        tainted=False))


async def _answer(client, card_id: str, **body: Any):
    return await client.post(f"/api/approvals/{card_id}/answer", json=body, headers=ORIGIN)


async def test_up_to_below_amount_is_422(cfg):
    alice = await register_user(cfg, "alice", PASSWORD)
    bot = await make_bot(cfg, alice.id, "Scout")
    card = await _stored(cfg, alice.id, bot.id, _step(_BUY_60))
    app = create_app(cfg)
    async with _signed_in(app, "alice") as client:
        shown = (await client.get(f"/api/approvals/{card.id}")).json()
        assert shown["purchase"] == {"host": HOST, "amount": "$60", "up_to": 60.0, "carries": True}
        for up_to in (59, 0, -5, UP_TO_MAX_TIMES * 60 + 1):       # the amount (60) is above the limit (50)
            refused = await _answer(client, card.id, answer="yes", up_to=up_to)
            assert refused.status_code == 422, up_to
        assert (await _answer(client, card.id, answer="no", up_to=60)).status_code == 422
        await app.state.spend_limit.set(alice.id, 0)                    # 0: at most 100 x the amount read
        assert (await _answer(client, card.id, answer="yes", up_to=6001)).status_code == 422
    still = await ApprovalStore(cfg).get(alice.id, card.id)
    assert still is not None and still.state is CardState.OPEN and still.purchase_up_to is None


async def test_up_to_on_a_non_purchase_card_is_422(cfg):
    alice = await register_user(cfg, "alice", PASSWORD)
    bot = await make_bot(cfg, alice.id, "Scout")
    task = PendingCall(tool="add_task", arguments={"title": "Socks"}, topic="tasks", title="Add a task")
    plain = await _stored(cfg, alice.id, bot.id, task)
    app = create_app(cfg)
    async with _signed_in(app, "alice") as client:
        assert (await client.get(f"/api/approvals/{plain.id}")).json()["purchase"] is None
        assert (await _answer(client, plain.id, answer="yes", up_to=60)).status_code == 422
    pay = await _stored(cfg, alice.id, bot.id, _step(_PAY))             # the Pay card keeps card money
    async with _signed_in(app, "alice") as client:
        assert (await _answer(client, pay.id, answer="yes", up_to=60)).status_code == 422
    assert (await ApprovalStore(cfg).get(alice.id, pay.id)).state is CardState.OPEN


# -- your Allow, through the real click ---------------------------------------------------------------------------

def _priced(amount: str) -> FakeScreenState:
    controls = (fake_target("button", "Buy now", 450, 200, tag="button", money="currency", money_amount=amount),)
    return FakeScreenState(url="https://shop.example/", title="Shop", targets=controls, text="Socks for sale",
                           on_click={"Buy now": "bought"})


PRICED_SHOP = script([
    ("shop", _priced("$60")),
    ("pricier", _priced("$75")),
    ("bought", FakeScreenState(url="https://shop.example/thanks", title="Thanks", text="Order 1234 placed")),
])


def _tool(name: str, **arguments: Any):
    return [ToolCallRequested(id=f"c-{name}", name=name, arguments=arguments), TurnDone("tool_use")]


_BUY = [_tool("look"), _tool("click", target={"text": "Buy now"}, expect="the order is placed"), say("Asked."),
        say("Bought it.")]


@dataclass
class _Rig:
    runner: TurnRunner
    talk: TalkStore
    store: ApprovalStore
    service: ApprovalService
    desk: Any
    user_id: str
    bot: Any
    thread_id: str

    async def parked(self) -> ApprovalCard:
        message = await self.talk.add_message(self.user_id, self.thread_id, "user", YOUR_MESSAGE)
        await self.runner.submit(self.user_id, WorkDraft(
            bot_id=self.bot.id, thread_id=self.thread_id, kind=WorkKind.MESSAGE, origin=ORIGIN_YOU,
            body=YOUR_MESSAGE, message_id=message.id))
        await wait_idle(self.runner)
        (card,) = await self.store.list_open(self.user_id)
        return card

    async def allow(self, card: ApprovalCard, up_to: float | None) -> ApprovalCard:
        await self.service.answer(self.user_id, card.id, "yes", up_to=up_to)
        await wait_idle(self.runner)
        closed = await self.store.get(self.user_id, card.id)
        assert closed is not None
        return closed

    async def state(self, item_id: str, kind: WorkKind = WorkKind.CARD_ANSWER) -> ApprovalState:
        now = "2026-12-10T10:00:00+00:00"
        item = WorkItem(id=item_id, user_id=self.user_id, bot_id=self.bot.id, thread_id=self.thread_id, kind=kind,
                        origin=ORIGIN_YOU, body="go", tainted=False, depth=0, parent_item_id=None, message_id=None,
                        state=WorkState.CLAIMED, run_id=None, inflight=None, result=None, result_tainted=False,
                        created_at=now, updated_at=now)
        inputs = await self.runner._with_approval(self.user_id, self.bot, RunInputs(items=(item,)))
        assert inputs.approval is not None
        return inputs.approval


async def _rig(cfg, screen) -> _Rig:
    user = await register_user(cfg, "alice", PASSWORD)
    bots, talk, events, desks = BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg)
    bot = await bots.create(user.id, BotDraft(name="Shopper", job="shops", instructions="", avatar=AVATAR))
    bot = await bots.update(user.id, bot.id, BotPatch(computer="linux"))
    desk = desks.for_bot(bot.id, "linux")
    await desk.start_browser()
    desk.serve_screen(screen)
    store, sessions, leases, control = ApprovalStore(cfg), SessionOks(), ComputerUseLease(), ControlLock()
    limits = SpendLimitStore(cfg)
    runner = TurnRunner(cfg, bots, talk, events, desks, RecordingModel(ScriptedTeamModel({"Shopper": _BUY})),
                        ActivityBoard(), approvals=ApprovalWiring(store, sessions, spend_limits=limits),
                        domain=build_domain_tools(cfg, events), control=control, cu_leases=leases)
    gate = Gate(cfg)
    executor = ApprovedCalls(runner.domain, gate, talk, events,
                             screen=ScreenReruns(cfg, bots, desks, gate, events, leases, control))
    service = ApprovalService(store, talk, events, runner, executor, sessions, spend_limits=limits)
    thread = await talk.create_thread(user.id, bot.id)
    return _Rig(runner, talk, store, service, desk, user.id, bot, thread.id)


def _answer_item(card: ApprovalCard):
    return SimpleNamespace(id=card.answer_item_id, kind=WorkKind.CARD_ANSWER)


async def test_approved_purchase_carries_remaining(cfg):
    rig = await _rig(cfg, PRICED_SHOP)
    card = await rig.parked()
    assert is_purchase_card(card)
    closed = await rig.allow(card, 120)
    assert closed.state is CardState.APPROVED and closed.purchase_up_to == 120.0
    assert rig.desk._screen_page.state_name == "bought"
    carried = (PurchaseAllowance("shop.example", 60.0, up_to=120.0),)   # Up to rides along for the chat line
    assert await approved_purchases(rig.store, rig.user_id, (_answer_item(closed),)) == carried
    assert await approved_purchases(rig.store, "someone-else", (_answer_item(closed),)) == ()
    assert await approved_purchases(None, rig.user_id, (_answer_item(closed),)) == ()
    message = SimpleNamespace(id=closed.answer_item_id, kind=WorkKind.MESSAGE)
    assert await approved_purchases(rig.store, rig.user_id, (message,)) == ()
    # the run your Allow starts: the limit and what is left of the card
    state = await rig.state(closed.answer_item_id)
    assert state.spend_limit == SPEND_LIMIT_DEFAULT and state.purchases == carried
    other = await rig.state("some-message", WorkKind.MESSAGE)
    assert other.spend_limit == SPEND_LIMIT_DEFAULT and other.purchases == ()
    handoff = await rig.state(closed.answer_item_id, WorkKind.HANDOFF)      # never outside your own chat
    assert handoff.spend_limit == 0.0 and handoff.purchases == ()
    assert ApprovalState("auto_edit", frozenset(), True).spend_limit == 0.0
    assert ApprovalState("auto_edit", frozenset(), True).purchases == ()


async def test_an_allow_with_no_up_to_or_the_amount_itself_carries_nothing(cfg):
    rig = await _rig(cfg, PRICED_SHOP)
    closed = await rig.allow(await rig.parked(), None)
    assert closed.state is CardState.APPROVED and closed.purchase_up_to is None
    assert await approved_purchases(rig.store, rig.user_id, (_answer_item(closed),)) == ()
    spent = SimpleNamespace(state=CardState.APPROVED, kind="ask", steps=(_step(_BUY_60),), purchase_up_to=60.0)

    class Cards:
        async def card_for_answer(self, user_id: str, item_id: str):
            return spent

    assert await approved_purchases(Cards(), "u1", (SimpleNamespace(id="a", kind=WorkKind.CARD_ANSWER),)) == ()


async def test_unread_amount_carries_nothing(cfg):
    rig = await _rig(cfg, SHOP)                              # "Buy now" with no amount anywhere
    card = await rig.parked()
    assert is_purchase_card(card) and approval_card_out(card).purchase.amount == ""
    closed = await rig.allow(card, 30)
    assert closed.state is CardState.APPROVED and rig.desk._screen_page.state_name == "bought"
    assert await approved_purchases(rig.store, rig.user_id, (_answer_item(closed),)) == ()
    assert (await rig.state(closed.answer_item_id)).purchases == ()


async def test_allow_with_changed_amount_does_not_click(cfg):
    rig = await _rig(cfg, PRICED_SHOP)
    card = await rig.parked()
    rig.desk._screen_page.state_name = "pricier"             # $60 became $75 before you said Allow
    closed = await rig.allow(card, 120)
    assert rig.desk.inputs == () and rig.desk._screen_page.state_name == "pricier"
    assert closed.state is CardState.FAILED
    results = [m for m in await rig.talk.list_messages(rig.user_id, rig.thread_id) if m.kind == "approval_result"]
    assert CHANGED_TEXT in results[0].body
    assert await approved_purchases(rig.store, rig.user_id, (_answer_item(closed),)) == ()
    assert (await rig.state(closed.answer_item_id)).purchases == ()


# -- every purchase that ran posts its line (fix round 1) ------------------------------------------------------------

async def _purchase_lines(rig: _Rig) -> list[str]:
    messages = await rig.talk.list_messages(rig.user_id, rig.thread_id)
    assert all((m.role, m.tainted) == ("system", False) for m in messages if m.kind == "purchase_line")
    return [m.body for m in messages if m.kind == "purchase_line"]


async def test_allow_posts_the_purchase_line_with_up_to(cfg):
    rig = await _rig(cfg, PRICED_SHOP)
    await rig.allow(await rig.parked(), 120)
    assert await _purchase_lines(rig) == ["Bought on shop.example · $60 · you allowed up to $120"]


async def test_allow_with_no_up_to_names_the_amount_itself(cfg):
    rig = await _rig(cfg, PRICED_SHOP)
    await rig.allow(await rig.parked(), None)
    assert await _purchase_lines(rig) == ["Bought on shop.example · $60 · you allowed up to $60"]


async def test_allow_of_an_unread_amount_says_you_allowed_it(cfg):
    rig = await _rig(cfg, SHOP)
    await rig.allow(await rig.parked(), 30)
    assert await _purchase_lines(rig) == ["Bought on shop.example · amount not shown · you allowed it"]


async def test_an_allow_that_did_not_click_posts_no_line(cfg):
    rig = await _rig(cfg, PRICED_SHOP)
    card = await rig.parked()
    rig.desk._screen_page.state_name = "pricier"
    closed = await rig.allow(card, 120)
    assert closed.state is CardState.FAILED and await _purchase_lines(rig) == []


def test_a_card_that_is_no_purchase_has_no_line():
    from roost.purchases.run_line import card_purchase_line
    assert card_purchase_line(_card(_click("Send"))) is None
