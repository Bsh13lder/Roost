"""Money words in a routine's own run (owner, 2026-11-27, M1 and M2; night-1's routine act reviewer).

A send, submit or accept beside a currency amount goes to the routine act reviewer with the amount as a field and
is judged on the routine's own instructions only: no allowance covers it, and Always is never offered on its skip.
Card money, the core paying words and credits over the cap never reach the reviewer. Credits show their cost."""

from __future__ import annotations

from itertools import count
from typing import Any

from roost.approvals.models import ApprovalState, PendingCall
from roost.computer_use.commit_words import commit_class
from roost.computer_use.fence import SiteFence
from roost.computer_use.gate_rules import judge_act
from roost.computer_use.models import ActResolution, Box, PageTarget, resolution_to_json
from roost.constants import CREDITS_PER_ACT_MAX
from roost.desk.page_dom import DomIndex
from roost.desk.page_targets import _extra
from roost.routine_review.act_check import ROUTINE_ACT_SYSTEM, check_input
from roost.routine_review.act_rules import may_routine_act
from roost.routine_review.guard import RoutinePage, act_facts
from roost.routine_review.models import RoutineSkip, may_allow
from roost.standing.models import StandingState
from roost.talk.verdict import GateContext

_FENCE = SiteFence(frozenset({"upwork.com"}))
_ACTS = frozenset({"click", "type", "press_key"})


def _target(text: str, **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=7, kind="button", text=text, tag="button", input_type="", box=Box(100, 200, 80, 30), form_method="",
        form_submit_text="", is_form_submit=False, link_host="", in_dialog="", in_consent=False,
        cross_origin_frame=False, editable=False, secret_field=False, searchish=False, expands=False)
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _click(text: str, **over: object) -> ActResolution:
    target = _target(text, **over)
    return ActResolution(tool="click", url="https://upwork.com/apply", host="upwork.com", target=target,
                         point=(140, 215), covered_by="", nav_host="", commit=commit_class(target))


def _ctx() -> GateContext:
    standing = StandingState(routine_id="r1", instructions="Send proposals to new jobs.", permissions=(),
                             today="2026-11-27")
    state = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True, standing=standing)
    return GateContext(allowed=_ACTS, tainted=True, approval=state, fence=_FENCE)


def _hire() -> ActResolution:
    return _click("Hire for $400", money="currency", money_amount="$400")


def _connects(n: int = 12) -> ActResolution:
    return _click(f"Send for {n} Connects", money="credits", money_amount=f"{n} Connects")


def _step(r: ActResolution) -> PendingCall:
    return PendingCall(tool="click", arguments={}, topic=None, title="Click", floor="commit_click",
                       act=resolution_to_json(r))


def _page(r: ActResolution) -> RoutinePage:
    return RoutinePage("Send proposals to new jobs.", ("Send on upwork.com",), (), _step(r))


# -- the gate ----------------------------------------------------------------------------------------------------

def test_a_priced_act_goes_to_the_routine_reviewer():
    assert may_routine_act(_ctx(), _hire(), "commit_click")
    assert judge_act("click", _hire(), _ctx(), _FENCE).reason == "routine_review"


def test_a_proposal_that_costs_connects_goes_to_the_routine_reviewer():
    assert judge_act("click", _connects(), _ctx(), _FENCE).reason == "routine_review"


def test_card_money_core_words_and_too_many_credits_never_reach_it():
    for r in (_click("Continue", money="card", is_form_submit=True, form_method="post"), _click("Send money"),
              _click("Pay now"), _connects(CREDITS_PER_ACT_MAX + 1)):
        assert not may_routine_act(_ctx(), r, "commit_click")
        assert judge_act("click", r, _ctx(), _FENCE).reason == "hard_floor"   # the card, never the reviewer


# -- the reviewer's input -------------------------------------------------------------------------------------------

def test_the_amount_is_a_field_and_no_allowance_covers_it():
    facts = act_facts(_page(_hire()))
    assert facts is not None and facts.money == "Amount on the page: $400" and facts.allowances == ()
    assert "<money>Amount on the page: $400</money>" in check_input(facts)
    assert "allowance never covers an amount" in ROUTINE_ACT_SYSTEM and "credits" in ROUTINE_ACT_SYSTEM


def test_credits_are_a_field_and_allowances_still_count():
    facts = act_facts(_page(_connects()))
    assert facts is not None and facts.money == "Costs 12 Connects"
    assert facts.allowances == ("Send on upwork.com",)
    assert "<money>Costs 12 Connects</money>" in check_input(facts)


def test_always_is_never_offered_on_a_priced_skip():
    def skip(r: ActResolution) -> RoutineSkip:
        return RoutineSkip(id="s1", user_id="u", bot_id="b", routine_id="r1", run_id="run", thread_id="t",
                           tool="click", state="open", step=_step(r), created_at="2026-11-27T10:00:00Z",
                           closed_at=None, act_host="upwork.com")
    assert not may_allow(skip(_hire()))
    assert may_allow(skip(_connects()))


# -- where currency is read: the label and a dialog, never a whole form ---------------------------------------------

_IDS = count(500)


def _el(tag: str, attrs: dict[str, str] | None = None, *kids: dict[str, Any], node_id: int | None = None) -> dict:
    flat = [part for pair in (attrs or {}).items() for part in pair]
    return {"backendNodeId": node_id or next(_IDS), "nodeType": 1, "localName": tag, "attributes": flat,
            "children": list(kids)}


def _text(value: str) -> dict:
    return {"backendNodeId": next(_IDS), "nodeType": 3, "nodeName": "#text", "nodeValue": value}


def _page_of(*kids: dict) -> DomIndex:
    root = {"backendNodeId": 1, "nodeType": 9, "nodeName": "#document", "children": [_el("body", {}, *kids)]}
    return DomIndex.build(root, "https://www.upwork.com/ab/proposals/job/apply")


def test_an_upwork_rate_in_the_form_is_no_price_on_submit_proposal():
    labels = {60: "Submit proposal", 61: "Hourly rate"}
    index = _page_of(_el("form", {}, _text("Your rate $25.00/hr. You'll receive $22.50/hr."),
                         _el("input", {"type": "text"}, node_id=61), _el("button", {}, node_id=60)))
    extra = _extra(index, 60, labels)
    assert (extra["money"], extra["money_amount"]) == ("", "")
    button = _target("Submit proposal", is_form_submit=True, form_method="get", money=extra["money"])
    assert commit_class(button) == "submit"
    owner = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True)
    ctx = GateContext(allowed=_ACTS, tainted=True, approval=owner, owner_chat=True, site_fresh=False, fence=_FENCE)
    r = ActResolution(tool="click", url="https://upwork.com/apply", host="upwork.com", target=button,
                      point=(1, 1), covered_by="", nav_host="", commit="submit")
    assert judge_act("click", r, ctx, _FENCE).reason == "owner_chat_act"


def test_a_total_in_a_dialog_still_prices_its_confirm():
    labels = {70: "Confirm"}
    index = _page_of(_el("div", {"role": "dialog"}, _el("form", {}, _text("Total €36"),
                                                         _el("button", {}, node_id=70))))
    assert index.money_of(70, "Confirm") == ("currency", "€36")


# -- Enter follows the browser: the first submit button, passing over a toggle -----------------------------------

def test_enter_is_the_first_submit_button_but_never_a_toggle():
    labels = {80: "Boost", 81: "Cover letter", 82: "Send for 12 Connects", 90: "Add item", 91: "Save", 92: "Name"}
    index = _page_of(
        _el("form", {}, _el("button", {"aria-pressed": "false"}, node_id=80), _el("textarea", {}, node_id=81),
            _el("button", {}, node_id=82)),
        _el("form", {}, _el("button", {}, node_id=90), _el("input", {"type": "submit"}, node_id=91),
            _el("input", {"type": "text"}, node_id=92)))
    assert index.form_facts(81, labels).submit_text == "Send for 12 Connects"
    assert index.form_facts(92, labels).submit_text == "Add item"          # the browser's default button
    role_switch = _page_of(_el("form", {}, _el("button", {"role": "switch"}, node_id=95),
                               _el("button", {}, node_id=96), _el("input", {}, node_id=97)))
    assert role_switch.form_facts(97, {95: "Boost", 96: "Send"}).submit_text == "Send"


# -- round 3 ------------------------------------------------------------------------------------------------------

def _skip(r: ActResolution) -> RoutineSkip:
    return RoutineSkip(id="s2", user_id="u", bot_id="b", routine_id="r1", run_id="run", thread_id="t", tool="click",
                       state="open", step=_step(r), created_at="2026-11-27T10:00:00Z", closed_at=None,
                       act_host="upwork.com")


def test_a_saved_card_order_never_reaches_the_routine_reviewer_nor_gets_always():
    order = _click("Place your order", form_method="post", is_form_submit=True)
    assert commit_class(order.target) == "spend"
    assert not may_routine_act(_ctx(), order, "commit_click")
    assert not may_allow(_skip(order))
    assert not may_allow(_skip(_click("Continue", money="card")))


def test_more_payment_hosts_count_as_card_money():
    for src in ("https://js.klarna.com/x", "https://web.squareup.com/x", "https://js.mollie.com/x",
                "https://buy.paddle.com/x", "https://pay.google.com/gp/p/ui/pay", "https://checkout.razorpay.com/x",
                "https://www.mercadopago.com.ar/x", "https://applepay.cdn-apple.com/x"):
        index = _page_of(_el("form", {}, _el("iframe", {"src": src}), _el("button", {}, node_id=400)))
        assert index.money_of(400, "Continue")[0] == "card", src
