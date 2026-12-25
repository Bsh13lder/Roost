"""Money words (owner, 2026-11-27, docs/plans/2026-11-27-roost-money-words.md §1): a site's own credits are not
money (M1), a currency amount goes to the reviewer on the bot's own model (M2), and card boxes or the core paying
words always ask."""

from __future__ import annotations

from dataclasses import replace
from itertools import count
from typing import Any

import pytest

from roost.computer_use.commit_words import commit_class, priced
from roost.computer_use.models import (
    ActResolution,
    Box,
    PageTarget,
    resolution_from_json,
    resolution_to_json,
    same_target,
)
from roost.computer_use.money_words import (
    amount_value,
    credits_count,
    find_amounts,
    find_credits,
    find_currency,
    money_fact,
    money_signal,
)
from roost.constants import CREDITS_PER_ACT_MAX, MONEY_AMOUNTS_MAX
from roost.desk.page_dom import DomIndex


def _t(text: str, kind: str = "button", **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=1, kind=kind, text=text, tag="button" if kind == "button" else "a", input_type="",
        box=Box(0, 0, 50, 20), form_method="", form_submit_text="", is_form_submit=False, link_host="",
        in_dialog="", in_consent=False, cross_origin_frame=False, editable=False, secret_field=False,
        searchish=False, expands=False,
    )
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _box(**over: object) -> PageTarget:
    fields: dict[str, object] = {"tag": "textarea", "input_type": "", "editable": True, **over}
    return _t("Cover letter", kind="field", **fields)


# -- the pure readers ---------------------------------------------------------------------------------------------

def test_find_credits_keeps_the_pages_own_noun():
    assert find_credits("Send for 12 Connects") == (12, "Connects")
    assert find_credits("Costs 1,000 créditos") == (1000, "créditos")
    assert find_credits("Send") is None
    assert find_credits("Pay $12") is None


def test_find_currency_reads_symbols_and_codes_before_or_after():
    assert find_currency("Hire for $400") == "$400"
    assert find_currency("Total 36,50 €") == "36,50 €"
    assert find_currency("Importe: EUR 36") == "EUR 36"
    assert find_currency("36 USD") == "36 USD"
    assert find_currency("US$ 25.00") == "US$ 25.00"
    assert find_currency("Send for 12 Connects") == ""
    assert find_currency("$HOME") == ""


def test_money_signal_order_card_then_currency_then_credits():
    assert money_signal("Continue", "", card=True) == ("card", "")
    assert money_signal("Send €50", "", card=False) == ("currency", "€50")
    assert money_signal("Send for 12 Connects", "Hello", card=False) == ("credits", "12 Connects")
    assert money_signal("Confirm", "Total €36", card=False) == ("currency", "€36")
    assert money_signal("Send", "Hello there", card=False) == ("", "")
    # round 3 (I1): currency anywhere beats credits, so a label can't hide a dialog's total
    assert money_signal("Confirm 5 credits", "Total €49, charged to Visa", card=False) == ("currency", "€49")


def test_every_amount_is_kept_so_the_total_is_never_lost():
    # round 3 (I2): "Shipping $5 … Total $500" gives the reviewer both, never just the first
    assert money_signal("Confirm", "Shipping $5. Total $500", card=False) == ("currency", "$5 · $500")
    assert find_amounts("Pay 400 usd, 40 euros, 20 pesos, 5 zł, 100 kr, SEK 30, ₺50") == (
        "400 usd", "40 euros", "20 pesos", "5 zł", "100 kr", "SEK 30", "₺50")
    assert find_amounts("Hire for 400 dollars") == ("400 dollars",)
    assert find_amounts("Try 2 more times") == () and find_amounts("200 TRY") == ("200 TRY",)
    many = " ".join(f"€{n}" for n in range(1, 20))
    kept = money_signal("Pay €99", many, card=False)[1].split(" · ")
    assert len(kept) == MONEY_AMOUNTS_MAX and kept[0] == "€99" and kept[-1] == "€19"


def test_every_credits_count_on_the_label_is_added_up():
    assert find_credits("Send for 12 Connects + 50 boost Connects") == (62, "Connects")
    big = _t("Send for 12 Connects + 50 boost Connects", money="credits", money_amount="62 Connects")
    assert commit_class(big) == "spend"


def test_money_fact_says_the_cost_in_words():
    assert money_fact(_t("Send for 12 Connects", money="credits", money_amount="12 Connects")) == "Costs 12 Connects"
    assert money_fact(_t("Hire", money="currency", money_amount="$400")) == "Amount on the page: $400"
    assert money_fact(_t("Send")) == ""
    assert credits_count(_t("x", money="credits", money_amount="62 Connects")) == 62
    assert credits_count(_t("x")) is None


# -- the review's test list: commit_class --------------------------------------------------------------------------

def test_a_proposal_that_costs_connects_is_a_send():
    send = _t("Send for 12 Connects", money="credits", money_amount="12 Connects")
    assert commit_class(send) == "send"
    assert not priced(send, "send")


def test_boost_alone_spends_and_boost_with_a_price_is_spend():
    assert commit_class(_t("Boost")) == "spend"                   # review C1: no money signal still pays
    assert commit_class(_t("Boost for €5", money="currency", money_amount="€5")) == "spend"
    assert commit_class(_t("Place bid", in_dialog="Bid", money="currency", money_amount="$25.00")) == "spend"


def test_a_paying_word_beside_a_send_still_pays():
    # review round 4: a credits count never lifts a paying word, so this asks (only a toggle Boost is browsing)
    assert commit_class(_t("Bid 12 Connects and send", money="credits", money_amount="12 Connects")) == "spend"


@pytest.mark.parametrize("kind,tag,input_type", [("checkbox", "input", "checkbox"), ("radio", "input", "radio"),
                                                  ("option", "div", ""), ("any", "label", "")])
def test_a_toggle_label_or_option_is_browsing_unless_it_pays(kind, tag, input_type):
    assert commit_class(_t("Boost", kind=kind, tag=tag, input_type=input_type)) == "browsing"
    assert commit_class(_t("Bid", kind=kind, tag=tag, input_type=input_type)) == "browsing"
    assert commit_class(_t("I agree to the terms", kind=kind, tag=tag, input_type=input_type)) == "browsing"
    assert commit_class(_t("Pay now", kind=kind, tag=tag, input_type=input_type)) == "spend"


def test_core_paying_words_always_spend():
    for label in ("Send money", "Enviar dinero", "Transfer money", "Pay", "Buy now", "Checkout", "Place order",
                  "Donate", "Top up", "Add funds"):
        assert commit_class(_t(label)) == "spend", label


def test_a_commit_word_beside_a_currency_amount_is_priced_not_spend():
    confirm = _t("Confirm", in_dialog="Booking", money="currency", money_amount="€36")
    assert commit_class(confirm) == "submit"
    assert priced(confirm, "submit")
    hire = _t("Hire for $400", money="currency", money_amount="$400")
    assert commit_class(hire) == "accept" and priced(hire, "accept")
    assert not priced(_t("Accept"), "accept")


def test_a_commit_word_in_a_card_form_or_beside_a_payment_frame_spends():
    assert commit_class(_t("Continue", form_method="post", is_form_submit=True, money="card")) == "spend"
    assert commit_class(_t("Confirm", money="card")) == "spend"
    # a scripted checkout form (no method) whose card boxes live in a Stripe frame: its typeless Continue pays
    assert commit_class(_t("Continue", form_method="get", is_form_submit=True, money="card")) == "spend"
    assert commit_class(_t("Continue", form_method="get", is_form_submit=True)) == "browsing"
    assert commit_class(_t("Back", money="card")) != "spend"


_SAVED_CARD = ("Place your order", "Confirm order", "Complete payment", "Submit payment", "Upgrade to Pro",
               "Renew now", "Subscribe", "Place bid", "Confirmar pedido")


@pytest.mark.parametrize("label", _SAVED_CARD)
def test_a_saved_card_checkout_with_no_money_signal_still_pays(label):
    """Review C1 (round 3): no card box, the total outside any dialog: a soft paying word still pays."""
    assert commit_class(_t(label)) == "spend"
    assert commit_class(_t(label, form_method="post", is_form_submit=True)) == "spend"
    assert commit_class(_t(label), key="Space") == "spend"
    assert commit_class(_box(form_submit_text=label, form_method="post"), key="Enter") == "spend"


_CREDITS_PAYING = ("Order · 3 credits", "Subscribe – 1 token", "Complete payment 1 credit", "Renew · uses 1 credit",
                   "Upgrade for 20 coins", "Confirmar pedido 2 créditos", "Place your order (earn 5 coins)")


@pytest.mark.parametrize("label", _CREDITS_PAYING)
def test_credits_never_lift_a_paying_word(label):
    """Review round 4 (Critical): a credits count on a paying word still pays, by click and by Enter."""
    found = find_credits(label)
    assert found is not None, label
    amount = f"{found[0]} {found[1]}"
    assert commit_class(_t(label, money="credits", money_amount=amount)) == "spend"
    box = _box(form_submit_text=label, money="credits", money_amount=amount)
    assert commit_class(box, key="Enter") == "spend"


def test_m1_still_sends_a_proposal_that_costs_connects():
    assert commit_class(_t("Send for 12 Connects", money="credits", money_amount="12 Connects")) == "send"
    assert commit_class(_t("Submit a proposal", money="credits", money_amount="12 Connects")) == "submit"
    assert commit_class(_t("Bid", money="currency", money_amount="$25")) == "spend"


def test_the_cap_reads_the_label_whatever_the_money_kind():
    """Review round 4: a dialog's "$25/hr" makes the money currency, but 80 Connects on the label still asks."""
    over = _t("Send for 80 Connects", in_dialog="Proposal", money="currency", money_amount="$25")
    assert commit_class(over) == "spend"
    twice = _t("Send for 12 Connects", visible_text="Send for 12 Connects", money="credits",
               money_amount="12 Connects")
    assert commit_class(twice) == "send"                        # the aria-label and its words are not added up


def test_the_total_is_never_dropped_by_the_cap():
    items = " ".join(f"Item ${n}" for n in range(1, 20))
    assert "$500" in money_signal("Confirm", f"Total $500. {items}", card=False)[1].split(" · ")
    far = f"Total $500. {'x' * 3000} {items}"
    kept = money_signal("Confirm", far, card=False)[1].split(" · ")
    assert "$500" in kept and "$19" in kept and len(kept) == MONEY_AMOUNTS_MAX
    after = " ".join(f"Item ${n}" for n in range(20, 39))
    middle = money_signal("Confirm", f"Fee $2. {items} Total $500 {after}", card=False)[1].split(" · ")
    assert middle[0] == "$2" and "$500" in middle and middle[-1] == "$38"   # first, largest, last


def test_amount_values_read_both_decimal_styles():
    assert amount_value("1.234,56 €") == amount_value("$1,234.56") == 1234.56
    assert amount_value("36,50 €") == 36.5 and amount_value("$1,000") == 1000 and amount_value("€5") == 5


def test_credits_over_the_cap_ask_like_a_payment():
    over = CREDITS_PER_ACT_MAX + 1
    big = _t(f"Send for {over} Connects", money="credits", money_amount=f"{over} Connects")
    assert commit_class(big) == "spend"
    at = _t(f"Send for {CREDITS_PER_ACT_MAX} Connects", money="credits",
            money_amount=f"{CREDITS_PER_ACT_MAX} Connects")
    assert commit_class(at) == "send"


def test_enter_reads_the_explicit_submit_or_the_last_typeless_button():
    box = _box(form_submit_text="Send for 12 Connects", money="credits", money_amount="12 Connects")
    assert commit_class(box, key="Enter") == "send"
    long_label = _box(form_submit_text="Submit this proposal for the client to read now please")
    assert commit_class(long_label, key="Enter") == "submit"


# -- same_target: a credits count may only stay or fall ----------------------------------------------------------

def _act(target: PageTarget, commit: str = "send") -> ActResolution:
    return ActResolution(tool="click", url="https://www.upwork.com/apply", host="www.upwork.com", target=target,
                         point=target.box.center(), covered_by="", nav_host="", commit=commit)  # type: ignore[arg-type]


def _connects(n: int) -> PageTarget:
    return _t(f"Send for {n} Connects", money="credits", money_amount=f"{n} Connects")


def test_a_send_card_made_at_12_connects_is_refused_at_62_and_kept_at_10():
    stored = _act(_connects(12))
    assert not same_target(stored, _act(_connects(62)))
    assert not same_target(stored, _act(_connects(13)))
    assert same_target(stored, _act(_connects(10)))
    assert same_target(stored, _act(_connects(12)))


def test_a_priced_amount_may_not_change():
    stored = _act(_t("Hire for $400", money="currency", money_amount="$400"), "accept")
    assert not same_target(stored, _act(_t("Hire for $4000", money="currency", money_amount="$4000"), "accept"))
    assert same_target(stored, _act(_t("Hire for $400", money="currency", money_amount="$400"), "accept"))


def test_an_old_stored_act_without_money_still_reads():
    data = resolution_to_json(_act(_t("Send")))
    target = {k: v for k, v in data["target"].items() if k not in ("money", "money_amount")}
    old = resolution_from_json({**data, "target": target})
    assert old.target is not None and (old.target.money, old.target.money_amount) == ("", "")
    assert same_target(old, _act(_t("Send")))


def test_a_price_that_appeared_after_the_card_asks_again():
    """Round 3 (M1): a card made with no money is refused when the control now shows money."""
    assert not same_target(_act(_t("Confirm")), _act(_t("Confirm", money="currency", money_amount="€36")))
    assert not same_target(_act(_t("Send for 12 Connects")), _act(_connects(12)))


def test_every_amount_must_stay_the_same():
    stored = _act(_t("Confirm", money="currency", money_amount="$5 · $500"), "submit")
    assert same_target(stored, _act(_t("Confirm", money="currency", money_amount="$500 · $5"), "submit"))
    assert not same_target(stored, _act(_t("Confirm", money="currency", money_amount="$5 · $900"), "submit"))


# -- the DOM: where the money signal comes from -------------------------------------------------------------------

_IDS = count(100)


def _el(tag: str, attrs: dict[str, str] | None = None, *kids: dict[str, Any], node_id: int | None = None) -> dict:
    flat = [part for pair in (attrs or {}).items() for part in pair]
    return {"backendNodeId": node_id or next(_IDS), "nodeType": 1, "localName": tag, "attributes": flat,
            "children": list(kids)}


def _text(value: str) -> dict:
    return {"backendNodeId": next(_IDS), "nodeType": 3, "nodeName": "#text", "nodeValue": value}


def _page(*kids: dict) -> DomIndex:
    root = {"backendNodeId": 1, "nodeType": 9, "nodeName": "#document", "children": [_el("body", {}, *kids)]}
    return DomIndex.build(root, "https://shop.example/checkout")


def test_a_payment_frame_in_the_form_makes_it_card_money():
    index = _page(_el("form", {"method": "post"},
                      _el("iframe", {"src": "https://js.stripe.com/v3/elements-inner-card.html"}),
                      _el("button", {"type": "submit"}, _text("Continue"), node_id=10)))
    assert index.money_of(10, "Continue") == ("card", "")


def test_a_payment_frame_outside_the_form_or_dialog_is_not_read():
    index = _page(_el("iframe", {"src": "https://js.stripe.com/v3/m-outer.html"}),
                  _el("form", {}, _el("button", {}, _text("Send"), node_id=11)))
    assert index.money_of(11, "Send") == ("", "")


def test_a_frame_from_another_host_is_no_payment_frame():
    index = _page(_el("form", {"method": "post"}, _el("iframe", {"src": "https://www.youtube.com/embed/x"}),
                      _el("button", {}, _text("Send"), node_id=12)))
    assert index.money_of(12, "Send") == ("", "")


def test_a_total_in_the_dialog_makes_confirm_currency():
    index = _page(_el("div", {"role": "dialog"}, _text("Your booking. Total €36"),
                      _el("button", {}, _text("Confirm"), node_id=13)))
    assert index.money_of(13, "Confirm") == ("currency", "€36")


def test_a_control_inside_a_payment_frame_is_card_money():
    index = _page(_el("iframe", {"src": "https://checkout.paypal.com/x"},
                      _el("button", {}, _text("Continue"), node_id=14)))
    assert index.money_of(14, "Continue")[0] == "card"


def test_enter_submit_text_is_the_first_submit_passing_over_a_boost_toggle():
    labels = {20: "Boost", 21: "Send for 12 Connects", 22: "Cover letter", 30: "Boost", 31: "Go", 33: "Box"}
    index = _page(_el("form", {}, _el("button", {"aria-pressed": "true"}, node_id=20),
                      _el("textarea", {}, node_id=22), _el("button", {}, node_id=21)),
                  _el("form", {}, _el("button", {}, node_id=30), _el("input", {"type": "submit"}, node_id=31),
                      _el("input", {"type": "text"}, node_id=33)))
    assert index.form_facts(22, labels).submit_text == "Send for 12 Connects"
    assert index.form_facts(33, labels).submit_text == "Boost"   # the browser's default button: the first one
    assert index.form_facts(20, labels).is_submit        # a typeless button still sends its form


def test_extra_fills_money_for_a_text_box_from_its_forms_submit():
    from roost.desk.page_targets import _extra
    labels = {40: "Cover letter", 41: "Send for 12 Connects"}
    index = _page(_el("form", {}, _text("Rate $25.00/hr"), _el("textarea", {}, node_id=40),
                      _el("button", {}, node_id=41)))
    extra = _extra(index, 40, labels)
    assert (extra["money"], extra["money_amount"]) == ("credits", "12 Connects")
    button = _extra(index, 41, labels)
    assert (button["money"], button["money_amount"]) == ("credits", "12 Connects")


def test_target_from_ax_carries_money():
    from roost.desk.page_targets import target_from_ax
    node = {"role": {"value": "button"}, "name": {"value": "Hire for $400"}, "backendDOMNodeId": 5}
    target = target_from_ax(node, Box(0, 0, 10, 10), {"tag": "button", "money": "currency", "money_amount": "$400"})
    assert (target.money, target.money_amount) == ("currency", "$400")
    assert replace(target, money="").money == ""
