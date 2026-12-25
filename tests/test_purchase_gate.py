"""Buy on your word, the gate (owner, 2026-12-10, docs/plans/2026-12-10-roost-buy-on-your-word-design.md): in your
own chat a purchase at or under your spend limit goes to the words check, one a Purchase card's allowance covers just
runs, and everything else keeps its card. Fixed rules only: no model, no page, no database."""

from __future__ import annotations

from dataclasses import replace

import pytest

from roost.approvals.models import ApprovalState
from roost.computer_use.commit_words import commit_class
from roost.computer_use.fence import SiteFence
from roost.computer_use.gate_rules import judge_act
from roost.computer_use.models import ActResolution, Box, PageTarget
from roost.purchases.gate import purchase_verdict
from roost.purchases.models import PurchaseAllowance
from roost.standing.models import StandingState
from roost.talk.gate import GateContext
from roost.talk.tool_catalog import CATALOG

_FENCE = SiteFence(frozenset({"upwork.com"}))
_LIMIT = 50.0
_STATE = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True, spend_limit=_LIMIT)


def _ctx(state: ApprovalState = _STATE, **changes: object) -> GateContext:
    """Your own chat after it read a page."""
    base = GateContext(allowed=frozenset(CATALOG), tainted=True, approval=state, owner_chat=True, fence=_FENCE)
    return replace(base, **changes)  # type: ignore[arg-type]


def _target(text: str, **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=7, kind="button", text=text, tag="button", input_type="", box=Box(100, 200, 80, 30), form_method="",
        form_submit_text="", is_form_submit=False, link_host="", in_dialog="", in_consent=False,
        cross_origin_frame=False, editable=False, secret_field=False, searchish=False, expands=False,
    )
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _buy(text: str = "Buy for $12", **over: object) -> ActResolution:
    target = _target(text, **{"money": "currency", "money_amount": "$12", **over})
    return ActResolution(tool="click", url="https://www.upwork.com/buy", host="www.upwork.com", target=target,
                         point=target.box.center(), covered_by="", nav_host="", commit=commit_class(target))


def _judge(act: ActResolution, ctx: GateContext) -> tuple[str, str]:
    verdict = judge_act("click", act, ctx, _FENCE)
    return verdict.decision, verdict.reason


def test_buy_under_limit_goes_to_words_check():
    assert _judge(_buy(), _ctx()) == ("do", "buy_on_word")
    assert _judge(_buy("Buy for $50", money_amount="$50"), _ctx()) == ("do", "buy_on_word")     # at the limit


def test_buy_over_limit_asks():
    assert _judge(_buy("Buy for $50.01", money_amount="$50.01"), _ctx()) == ("ask", "hard_floor")
    # "1.234,56 €" is 1234.56, never 1.23
    assert _judge(_buy("Pagar 1.234,56 €", money_amount="1.234,56 €"), _ctx()) == ("ask", "hard_floor")


def test_the_largest_amount_around_a_bare_button_is_the_one_compared():
    assert _judge(_buy("Buy now", money_amount="$5 · $45 · $60"), _ctx()) == ("ask", "hard_floor")


def test_enter_is_judged_by_the_button_it_submits():
    """Enter in "Amount (min €5)" submits "Buy now €500": over the limit, so the Purchase card."""
    box = _target("Amount (min €5)", kind="field", tag="input", input_type="text", editable=True,
                  form_submit_text="Buy now €500", is_form_submit=False, money="currency", money_amount="€5")
    enter = ActResolution(tool="press_key", url="https://www.upwork.com/buy", host="www.upwork.com", target=box,
                          point=box.box.center(), covered_by="", nav_host="", commit="spend")
    verdict = judge_act("press_key", enter, _ctx(), _FENCE)
    assert (verdict.decision, verdict.reason) == ("ask", "hard_floor")
    cheap = replace(enter, target=replace(box, form_submit_text="Buy now €5"))
    assert judge_act("press_key", cheap, _ctx(), _FENCE).reason == "buy_on_word"


def test_one_purchase_on_your_word_per_run():
    """Once one went out on your word, the next in that run is the Purchase card; an allowance still covers."""
    bought = replace(_STATE, bought_on_word=True)
    assert _judge(_buy(), _ctx(bought)) == ("ask", "hard_floor")
    covered = replace(bought, purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
    assert _judge(_buy(), _ctx(covered)) == ("do", "purchase_allowed")


def test_an_unknown_button_beside_a_price_is_no_purchase():
    """"Save" in a dialog that shows "$25/hr": not a purchase, so its old path (the reviewer or its card)."""
    save = _buy("Save", in_dialog="Your rate $25/hr", money_amount="$25")
    assert purchase_verdict(_ctx(), save, "commit_click") is None
    assert _judge(save, _ctx()) == ("do", "auto_review")
    zap = _buy("Zap it · $12")
    assert _judge(zap, _ctx()) == ("do", "buy_on_word")


def test_unread_amount_asks():
    assert _judge(_buy("Buy now", money="", money_amount=""), _ctx()) == ("ask", "hard_floor")


def test_zero_limit_always_asks():
    zero = replace(_STATE, spend_limit=0.0)
    assert _judge(_buy(), _ctx(zero)) == ("ask", "hard_floor")
    assert _judge(_buy("Buy for $0.01", money_amount="$0.01"), _ctx(zero)) == ("ask", "hard_floor")


def test_allowance_covers_then_runs_out():
    buy = _buy("Buy for $50", money_amount="$50")
    for limit in (0.0, _LIMIT):          # the allowance needs no limit and comes before the words check
        covered = replace(_STATE, spend_limit=limit, purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
        assert _judge(buy, _ctx(covered)) == ("do", "purchase_allowed")
    left = replace(_STATE, spend_limit=0.0, purchases=(PurchaseAllowance("www.upwork.com", 10.0),))
    assert _judge(buy, _ctx(left)) == ("ask", "hard_floor")


def test_an_allowance_is_for_its_own_site_only():
    other = replace(_STATE, spend_limit=0.0, purchases=(PurchaseAllowance("shop.example", 60.0),))
    assert _judge(_buy(), _ctx(other)) == ("ask", "hard_floor")
    bare = replace(_STATE, spend_limit=0.0, purchases=(PurchaseAllowance("upwork.com", 60.0),))
    assert _judge(_buy(), _ctx(bare)) == ("do", "purchase_allowed")       # www. or not: one site


def test_an_allowance_never_covers_an_unread_amount():
    covered = replace(_STATE, purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
    assert _judge(_buy("Buy now", money="", money_amount=""), _ctx(covered)) == ("ask", "hard_floor")


@pytest.mark.parametrize("mode", ["ask", "plan"])
def test_ask_me_first_and_plan_keep_the_card(mode):
    state = replace(_STATE, mode=mode, purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
    assert purchase_verdict(_ctx(state), _buy(), "commit_click") is None
    assert _judge(_buy(), _ctx(state)) == ("ask", "hard_floor")


def test_browsing_ask_first_keeps_the_card():
    state = replace(_STATE, ask_topics=frozenset({"browsing"}), purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
    assert purchase_verdict(_ctx(state), _buy(), "commit_click") is None
    assert _judge(_buy(), _ctx(state)) == ("ask", "hard_floor")


_ROUTINE = StandingState("r1", "", (), "2026-12-10")


@pytest.mark.parametrize("changes", [
    {"owner_chat": False},                                    # a handoff or a room
    {"owner_chat": False, "chain": True},
    {"approval": replace(_STATE, cards=False)},               # nobody to show a card
    {"approval": replace(_STATE, standing=_ROUTINE)},         # a routine's own run
])
def test_routine_and_handoff_unchanged(changes):
    """The same verdict as before this task: a limit and an allowance change nothing outside your own chat."""
    with_money = _ctx(**changes)
    state = replace(with_money.approval, spend_limit=_LIMIT, purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
    plain = replace(with_money.approval, spend_limit=0.0, purchases=())
    assert purchase_verdict(replace(with_money, approval=state), _buy(), "commit_click") is None
    assert (judge_act("click", _buy(), replace(with_money, approval=state), _FENCE)
            == judge_act("click", _buy(), replace(with_money, approval=plain), _FENCE))
    assert judge_act("click", _buy(), replace(with_money, approval=state), _FENCE).decision != "do"


def test_card_money_is_untouched():
    """The Pay card path: card money is never a purchase on your word, whatever the limit or an allowance says."""
    state = replace(_STATE, purchases=(PurchaseAllowance("www.upwork.com", 60.0),))
    for over in ({"money": "card"}, {"form_has_card": True}):
        pay = _buy("Pay $12", **over)
        assert purchase_verdict(_ctx(state), pay, "commit_click") is None
        assert _judge(pay, _ctx(state)) == ("ask", "hard_floor")


def test_a_bid_or_a_send_beside_an_amount_is_no_purchase():
    """M2: money you quote keeps the reviewer on your words; a site's credits are not money (M1)."""
    bid = _buy("Submit proposal", money_amount="$400")
    assert purchase_verdict(_ctx(), bid, "commit_click") is None
    assert _judge(bid, _ctx())[1] not in ("buy_on_word", "purchase_allowed")
    credits = _buy("Send for 12 Connects", money="credits", money_amount="12 Connects")
    assert purchase_verdict(_ctx(), credits, "commit_click") is None


def test_only_a_committing_click_or_key_is_judged():
    assert purchase_verdict(_ctx(), _buy(), "typed_text") is None
    assert purchase_verdict(_ctx(), replace(_buy(), tool="type"), "commit_click") is None
