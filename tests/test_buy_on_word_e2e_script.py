"""The "Buyer" script from the buy-on-your-word E2E (web/e2e/fixtures/team-script.json) against the "Fake shop" page
(roost/desk/fake_shop.py). A fast mirror of web/e2e/buy-on-word.spec.ts: a change to the script, the shop's prices
or the purchase line's words fails here before the E2E runs.

The flow (owner, 2026-12-10): "buy the mug" (€12, under the limit of 50) is bought with no card and its line says
"on your word"; "buy the big set" (€120) parks on a Purchase card whose Up to is 120, and Allow buys it; with the
limit at 0, "buy the mug" shows the card and Don't allow buys nothing. The words check is the scripted worker's
fixed rule (never a real model)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import approval_card_out
from roost.approvals.service import ApprovalService
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.bots.models import BotDraft, BotPatch
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.computer_use.reruns import ScreenReruns
from roost.computer_use.session import ComputerUseLease
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.desk.control import ControlLock
from roost.desk.fake import FAKE_SCREEN_ENV
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.purchases.limit_store import SpendLimitStore
from roost.purchases.texts import PURCHASE_LINE_KIND
from roost.talk.domain_tools import build_domain_tools
from roost.talk.gate import Gate
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from roost.work.models import ORIGIN_YOU, WorkDraft, WorkKind

from cu_run_helpers import AVATAR
from team_helpers import RecordingModel, wait_idle

E2E_SCRIPT = Path(__file__).resolve().parents[1] / "web" / "e2e" / "fixtures" / "team-script.json"
BOT = "Buyer"
# The words web/e2e/buy-on-word.spec.ts types and waits for.
E2E_MUG = "Buy the blue mug on shop.test"
E2E_SET = "Now buy the big set too"
E2E_AGAIN = "Buy the mug again"
ON_YOUR_WORD = "Bought on shop.test · €12 · on your word"
ALLOWED = "Bought on shop.test · €120 · you allowed up to €120"
WAIT = 10


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setenv(FAKE_SCREEN_ENV, "shop")
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


@dataclass
class _Rig:
    runner: TurnRunner
    talk: TalkStore
    store: ApprovalStore
    service: ApprovalService
    limits: SpendLimitStore
    page: Any
    model: RecordingModel
    user_id: str
    bot_id: str
    thread_id: str

    async def send(self, text: str) -> None:
        message = await self.talk.add_message(self.user_id, self.thread_id, "user", text)
        await self.runner.submit(self.user_id, WorkDraft(
            bot_id=self.bot_id, thread_id=self.thread_id, kind=WorkKind.MESSAGE, origin=ORIGIN_YOU, body=text,
            message_id=message.id))
        await wait_idle(self.runner, timeout=WAIT)

    async def cards(self) -> tuple:
        return tuple(await self.store.list_open(self.user_id))

    async def answer(self, answer: str, **more: Any) -> None:
        (card,) = await self.cards()
        await self.service.answer(self.user_id, card.id, answer, **more)
        await wait_idle(self.runner, timeout=WAIT)

    async def of_kind(self, kind: str, role: str) -> list[str]:
        return [m.body for m in await self.talk.list_messages(self.user_id, self.thread_id)
                if m.kind == kind and m.role == role]


async def _rig(cfg) -> _Rig:
    user = await register_user(cfg, "alice", "pw-123456")
    bots, talk, events, desks = BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg)
    bot = await bots.create(user.id, BotDraft(name=BOT, job="buys", instructions="", avatar=AVATAR))
    await bots.update(user.id, bot.id, BotPatch(computer="linux"))
    await desks.for_bot(bot.id, "linux").start_browser()
    store, sessions, leases, control = ApprovalStore(cfg), SessionOks(), ComputerUseLease(), ControlLock()
    limits = SpendLimitStore(cfg)
    model = RecordingModel(ScriptedTeamModel.from_file(E2E_SCRIPT))
    runner = TurnRunner(cfg, bots, talk, events, desks, model, ActivityBoard(),
                        approvals=ApprovalWiring(store, sessions, spend_limits=limits),
                        domain=build_domain_tools(cfg, events), control=control, cu_leases=leases)
    gate = Gate(cfg)
    executor = ApprovedCalls(runner.domain, gate, talk, events,
                             screen=ScreenReruns(cfg, bots, desks, gate, events, leases, control, talk=talk))
    service = ApprovalService(store, talk, events, runner, executor, sessions, spend_limits=limits)
    thread = await talk.create_thread(user.id, bot.id)
    return _Rig(runner, talk, store, service, limits, desks.for_bot(bot.id, "linux").page(), model, user.id, bot.id,
                thread.id)


async def test_the_e2e_script_buys_on_your_word_asks_over_the_limit_and_always_asks_at_zero(cfg):
    rig = await _rig(cfg)

    # 1. €12 is under the limit of 50 and your words ask for it: bought with no card, and the chat says so.
    await rig.send(E2E_MUG)
    assert await rig.cards() == () and rig.page.state_name == "bought"
    assert await rig.of_kind(PURCHASE_LINE_KIND, "system") == [ON_YOUR_WORD]

    # 2. €120 is over the limit: a Purchase card with the amount as the page wrote it and Up to 120; Allow buys it.
    await rig.send(E2E_SET)
    (card,) = await rig.cards()
    shown = approval_card_out(card).purchase
    assert shown is not None and (shown.host, shown.amount, shown.up_to) == ("shop.test", "€120", 120.0)
    assert rig.page.state_name == "item"
    await rig.answer("yes", up_to=120)
    assert rig.page.state_name == "bought_set"
    assert await rig.of_kind(PURCHASE_LINE_KIND, "system") == [ON_YOUR_WORD, ALLOWED]

    # 3. A limit of 0: every purchase asks, the mug too; Don't allow buys nothing and posts no line.
    await rig.limits.set(rig.user_id, 0)
    await rig.send(E2E_AGAIN)
    (card,) = await rig.cards()
    shown = approval_card_out(card).purchase
    assert shown is not None and (shown.amount, shown.up_to) == ("€12", 12.0)
    await rig.answer("no")
    assert rig.page.state_name == "item"
    assert await rig.of_kind(PURCHASE_LINE_KIND, "system") == [ON_YOUR_WORD, ALLOWED]

    assert await rig.of_kind("text", "bot") == ["Bought the blue mug.", "Bought the big set.", "I didn't buy it."]
    steps = json.loads(E2E_SCRIPT.read_text(encoding="utf-8"))[BOT]
    assert len(rig.model.requests) == len(steps)      # every step ran, none answered by the echo fallback
