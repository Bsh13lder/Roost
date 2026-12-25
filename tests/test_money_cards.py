"""Money words on the gate, the cards and the reviewers (owner, 2026-11-27, M1 and M2).

A proposal that costs Connects runs in your own chat and shows its cost; a send, submit or accept beside a currency
amount never just runs: the reviewer on the bot's own model gets the amount as a fact (your words, or Full auto),
else the card asks; card boxes and the core paying words always ask, and only a card form is a Pay card. Every
model here is scripted."""

from __future__ import annotations

from dataclasses import replace
from typing import AsyncIterator

import pytest

from roost.approvals.models import ApprovalCard, ApprovalState, PendingCall
from roost.approvals.rows import with_rows
from roost.auto_review.check import ASKED_REVIEW_SYSTEM, REVIEW_SYSTEM, ReviewFacts
from roost.auto_review.check import check_input as review_input
from roost.auto_review.guard import ReviewPage, review_facts
from roost.computer_use.commit_words import commit_class
from roost.computer_use.fence import SiteFence
from roost.computer_use.gate_rules import judge_act
from roost.computer_use.models import ActResolution, Box, PageTarget, resolution_to_json
from roost.constants import CREDITS_PER_ACT_MAX
from roost.desk.fake_shop import FAKE_SHOP
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, ToolSpec, TurnDone
from roost.owner_words.check import CHECK_SYSTEM as OWNER_SYSTEM
from roost.owner_words.check import OwnerFacts, words_fit
from roost.owner_words.check import check_input as owner_input
from roost.owner_words.guard import owner_facts
from roost.payments.pay_card import is_pay_card
from roost.standing.check import CHECK_SYSTEM as STANDING_SYSTEM
from roost.standing.check import ActFacts
from roost.standing.check import check_input as standing_input
from roost.standing.guard import act_facts
from roost.standing.models import StandingMatch
from roost.talk.gate import GateContext
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_def import ToolDef

_EMPTY = {"type": "object", "properties": {}}
_CATALOG = {**CATALOG, **{n: ToolDef(ToolSpec(n, n, _EMPTY), "act") for n in ("click", "type", "press_key")}}
_FENCE = SiteFence(frozenset({"upwork.com", "shop.example"}))


class Saying:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


def _target(text: str, **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=7, kind="button", text=text, tag="button", input_type="", box=Box(100, 200, 80, 30), form_method="",
        form_submit_text="", is_form_submit=False, link_host="", in_dialog="", in_consent=False,
        cross_origin_frame=False, editable=False, secret_field=False, searchish=False, expands=False)
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _click(text: str, *, words: str = "", **over: object) -> ActResolution:
    target = _target(text, **over)
    return ActResolution(tool="click", url="https://www.upwork.com/apply", host="www.upwork.com", target=target,
                         point=target.box.center(), covered_by="", nav_host="", commit=commit_class(target),
                         owner_words=words)


def _connects(n: int = 12, **over: object) -> ActResolution:
    return _click(f"Send for {n} Connects", money="credits", money_amount=f"{n} Connects", **over)


def _hire(**over: object) -> ActResolution:
    return _click("Hire for $400", money="currency", money_amount="$400", **over)


def _ctx(*, auto_review: bool = False, owner_chat: bool = True) -> GateContext:
    state = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True, auto_review=auto_review)
    return GateContext(allowed=frozenset(_CATALOG), tainted=True, approval=state, owner_chat=owner_chat,
                       site_fresh=False, fence=_FENCE)


# -- the gate ---------------------------------------------------------------------------------------------------

def test_a_proposal_that_costs_connects_just_sends_in_your_own_chat():
    verdict = judge_act("click", _connects(), _ctx(), _FENCE)
    assert (verdict.decision, verdict.reason) == ("do", "owner_chat_act")


def test_too_many_connects_ask_like_a_payment():
    verdict = judge_act("click", _connects(CREDITS_PER_ACT_MAX + 1, words="send it"), _ctx(auto_review=True), _FENCE)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")


def test_a_priced_hire_never_just_runs_and_goes_to_your_words_check():
    assert judge_act("click", _hire(), _ctx(), _FENCE).reason == "hard_floor"        # no quote, no Full auto: a card
    verdict = judge_act("click", _hire(words="hire her for 400 dollars"), _ctx(), _FENCE)
    assert (verdict.decision, verdict.reason) == ("do", "owner_words")             # the model check still decides


def test_a_priced_confirm_goes_to_the_auto_reviewer_in_full_auto():
    confirm = _click("Confirm", in_dialog="Booking", money="currency", money_amount="€36")
    assert commit_class(confirm.target) == "submit"
    verdict = judge_act("click", confirm, _ctx(auto_review=True), _FENCE)
    assert (verdict.decision, verdict.reason) == ("do", "auto_review")
    assert judge_act("click", confirm, _ctx(auto_review=False), _FENCE).reason == "hard_floor"


@pytest.mark.parametrize("label", ["Send money", "Pay now", "Checkout"])
def test_core_paying_words_ask_with_no_model(label):
    verdict = judge_act("click", _click(label, words=f"please {label.lower()}"), _ctx(auto_review=True), _FENCE)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")


def test_a_card_form_asks_with_no_model():
    verdict = judge_act("click", _click("Continue", money="card", is_form_submit=True,
                                                 form_method="get", words="continue please"), _ctx(auto_review=True),
                        _FENCE)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")


# -- the reviewers get the money as a fact ------------------------------------------------------------------------

def test_your_words_check_is_told_the_cost_and_the_amount():
    assert "<money>Costs 12 Connects</money>" in owner_input(owner_facts(_connects(words="send it"), {}))
    assert "<money>Amount on the page: $400</money>" in owner_input(owner_facts(_hire(words="hire"), {}))
    assert "<money>" not in owner_input(OwnerFacts("send it", "x.com", "send", "Send", None))
    assert "credits" in OWNER_SYSTEM and "amount" in OWNER_SYSTEM


async def test_your_words_check_sends_the_amount_to_the_model():
    model = Saying("fits")
    assert await words_fit(model, owner_facts(_hire(words="hire her for $400"), {})) is True
    assert "$400" in model.requests[0].turns[-1].text


def test_the_auto_reviewer_is_told_the_money_and_credits_are_not_money():
    page = ReviewPage(request="book the hotel", title="Booking")
    facts = review_facts(_click("Confirm", money="currency", money_amount="€36"), {}, page)
    assert "<money>Amount on the page: €36</money>" in review_input(facts)
    assert "<money>" not in review_input(ReviewFacts("r", "h", "t", "l", "", "button", "", ""))
    for system in (REVIEW_SYSTEM, ASKED_REVIEW_SYSTEM):
        assert "credits" in system and "amount" in system


def test_the_routine_check_is_told_the_money():
    match = StandingMatch("p1", "www.upwork.com", "send", consume=True)
    facts = act_facts(match, _connects(), {})
    assert "<money>Costs 12 Connects</money>" in standing_input("Send proposals", facts)
    assert "<money>" not in standing_input("x", ActFacts("x.com", "post", "Post", None))
    assert "amount" in STANDING_SYSTEM


# -- the cards ----------------------------------------------------------------------------------------------------

def _step(act: ActResolution) -> PendingCall:
    return PendingCall(tool="click", arguments={"expect": "sent"}, topic=None, title="Send proposal",
                       floor="commit_click", act=resolution_to_json(act))


def _card(act: ActResolution) -> ApprovalCard:
    step = with_rows(_step(act))
    assert step is not None
    return ApprovalCard(id="c1", user_id="u", bot_id="b", thread_id="t", work_item_id=None, kind="ask",
                        state="open", steps=(step,), request="", tainted=False, session_offer=False,
                        answer_item_id=None, created_at="2026-11-27T10:00:00Z", closed_at=None)


def test_a_send_card_shows_what_it_costs():
    rows = {row.label: row.value for row in _card(_connects()).steps[0].rows}
    assert rows["Costs"] == "12 Connects" and rows["What it does"] == "Sends something"
    hire = {row.label: row.value for row in _card(_hire()).steps[0].rows}
    assert hire["Amount"] == "$400"
    plain = {row.label for row in _card(_click("Send")).steps[0].rows}
    assert "Costs" not in plain and "Amount" not in plain


def test_only_a_card_form_is_a_pay_card():
    assert is_pay_card(_card(_click("Continue", money="card", form_method="post", is_form_submit=True)))
    assert is_pay_card(_card(_click("Continue", form_has_card=True, form_method="post", is_form_submit=True)))
    assert not is_pay_card(_card(_click("Pay now")))                    # a spend with no card boxes: a plain card
    assert not is_pay_card(_card(_connects(CREDITS_PER_ACT_MAX + 5)))
    assert not is_pay_card(_card(_hire()))


def test_the_fake_shops_pay_button_sits_in_its_card_form():
    pay = FAKE_SHOP["pay"].targets[-1]
    assert pay.money == "card" and commit_class(pay) == "spend"
    assert is_pay_card(_card(replace(_click("x"), target=pay, commit="spend")))
