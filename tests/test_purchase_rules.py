"""Buy on your word (owner, 2026-12-10, docs/plans/2026-12-10-roost-buy-on-your-word-design.md): the pure rules that
read a purchase and its amount from the page. No model, no page, no database."""

from __future__ import annotations

import pytest

from roost.computer_use.models import ActResolution, Box, CommitClass, PageTarget
from roost.purchases.constants import AMOUNT_BOX_WORDS, NUMBER_TEXT_MAX, SPEND_LIMIT_DEFAULT, UP_TO_MAX_TIMES
from roost.purchases.rules import (
    is_amount_box, is_number_text, is_purchase, purchase_amount, purchase_amount_text,
)


def _t(text: str, kind: str = "button", **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=1, kind=kind, text=text, tag="button" if kind == "button" else "a", input_type="",
        box=Box(0, 0, 50, 20), form_method="", form_submit_text="", is_form_submit=False, link_host="",
        in_dialog="", in_consent=False, cross_origin_frame=False, editable=False, secret_field=False,
        searchish=False, expands=False,
    )
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _box(label: str, **over: object) -> PageTarget:
    fields: dict[str, object] = {"tag": "input", "input_type": "text", "editable": True, **over}
    return _t(label, kind="field", **fields)


def _r(target: PageTarget | None, *, tool: str = "click", commit: CommitClass = "unknown") -> ActResolution:
    return ActResolution(tool=tool, url="https://shop.example/cart", host="shop.example",  # type: ignore[arg-type]
                         target=target, point=(10, 10), covered_by="", nav_host="", commit=commit)


def test_constants_are_the_briefs():
    assert SPEND_LIMIT_DEFAULT == 50.0
    assert UP_TO_MAX_TIMES == 100
    assert NUMBER_TEXT_MAX == 16
    assert AMOUNT_BOX_WORDS == ("price", "bid", "amount", "quantity", "qty", "rate", "budget", "offer", "precio",
                                "importe", "cantidad", "oferta")


# -- the amount ---------------------------------------------------------------------------------------------------

def test_purchase_amount_prefers_own_label():
    target = _t("Buy for $12", in_dialog="Checkout", money="currency", money_amount="$12 · $500")
    assert purchase_amount(target) == 12.0


def test_purchase_amount_reads_the_words_inside_before_the_aria_name():
    target = _t("Buy", visible_text="Buy for $12", money="currency", money_amount="$12 · $500")
    assert purchase_amount(target) == 12.0


def test_purchase_amount_takes_largest_without_label():
    target = _t("Buy now", in_dialog="Checkout", money="currency", money_amount="$5 · $45 · $50")
    assert purchase_amount(target) == 50.0


def test_purchase_amount_reads_both_number_styles():
    assert purchase_amount(_t("Pagar 1.234,56 €", money="currency", money_amount="1.234,56 €")) == 1234.56
    assert purchase_amount(_t("Pay $1,234.56", money="currency", money_amount="$1,234.56")) == 1234.56
    assert purchase_amount(_t("Comprar", money="currency", money_amount="36,50 € · 1.234,56 €")) == 1234.56
    assert purchase_amount(_t("Buy", money="currency", money_amount="$36.50 · $1,234.56")) == 1234.56


def test_purchase_amount_reads_thousands_only():
    assert purchase_amount(_t("Buy for $1,000")) == 1000.0
    assert purchase_amount(_t("Comprar por 1.000 €")) == 1000.0
    assert purchase_amount(_t("Buy", money="currency", money_amount="€1.000.000 · €5")) == 1_000_000.0


def test_enter_reads_the_amount_of_the_button_it_submits():
    """Enter in a box labelled "Amount (min €5)" buys what "Buy now €500" says, never the box's own €5."""
    box = _box("Amount (min €5)", form_submit_text="Buy now €500", money="currency", money_amount="€5")
    assert purchase_amount(box, "press_key") == 500.0
    assert purchase_amount_text(box, "press_key") == "€500"
    assert purchase_amount(box) == 5.0                                    # a click on the box itself: its own label


def test_enter_takes_the_largest_of_the_button_and_what_is_around():
    box = _box("Quantity", form_submit_text="Buy for €5", money="currency", money_amount="€5 · €500")
    assert purchase_amount(box, "press_key") == 500.0
    bare = _box("Quantity", form_submit_text="Buy now", money="currency", money_amount="€5 · €45")
    assert purchase_amount(bare, "press_key") == 45.0
    assert purchase_amount(_box("Quantity", form_submit_text="Buy now"), "press_key") is None


def test_no_amount_is_none():
    assert purchase_amount(_t("Buy now")) is None
    assert purchase_amount(_t("Buy now", money="currency", money_amount="")) is None


def test_credits_are_no_amount():
    """A site's own credits are not money (M1): "12 Connects" is never read as 12 of a currency."""
    assert purchase_amount(_t("Order · 3 credits", money="credits", money_amount="3 credits")) is None


# -- what counts as a purchase ------------------------------------------------------------------------------------

def test_is_purchase():
    assert is_purchase(_r(_t("Buy now"))) is True                                                    # spend
    assert is_purchase(_r(_t("Zap it · $12", money="currency", money_amount="$12"))) is True         # unknown + €
    assert is_purchase(_r(_t("Submit proposal", money="currency", money_amount="$400"))) is False    # a bid
    assert is_purchase(_r(_t("Pay now", money="card", money_amount="$12"))) is False                 # the Pay card
    assert is_purchase(_r(_t("Pay now", form_has_card=True))) is False
    assert is_purchase(_r(_t("Send for 12 Connects", money="credits", money_amount="12 Connects"))) is False


def test_is_purchase_reads_an_unknown_button_only_with_a_price_on_its_own_label():
    """A "Save" or "Done" in a dialog that shows "$25/hr" is no purchase: the amount must be on the button itself."""
    assert is_purchase(_r(_t("Save", in_dialog="Rate $25/hr", money="currency", money_amount="$25"))) is False
    assert is_purchase(_r(_t("Zap it", money="currency", money_amount="$12"))) is False              # nearby only
    assert is_purchase(_r(_t("Zap", visible_text="Zap it · $12", money="currency", money_amount="$12"))) is True
    assert is_purchase(_r(_t("Zap it · $12", visible_text="Zap", money="currency", money_amount="$12"))) is True
    assert is_purchase(_r(_t("Buy now", money="currency", money_amount="$12"))) is True              # spend: unchanged
    assert is_purchase(_r(_t("Zap it"))) is False
    assert is_purchase(_r(_t("Zap it", money="credits", money_amount="3 credits"))) is False


def test_is_purchase_is_a_click_or_a_key_never_typing():
    box = _box("Card holder")
    assert is_purchase(_r(_t("Buy now"), tool="press_key", commit="spend")) is True
    priced = _box("Code", form_submit_text="Zap it · $5", money="currency", money_amount="$5")
    assert is_purchase(_r(priced, tool="press_key")) is True              # Enter: the button it submits is the label
    assert is_purchase(_r(_box("Amount $5", money="currency", money_amount="$5"), tool="press_key")) is False
    assert is_purchase(_r(box, tool="press_key", commit="submit")) is False
    assert is_purchase(_r(box, tool="type", commit="spend")) is False


def test_is_purchase_needs_a_control():
    assert is_purchase(_r(None, tool="press_key", commit="spend")) is False


# -- the boxes a number may be typed into -------------------------------------------------------------------------

@pytest.mark.parametrize("label", ["Bid", "Your price", "Cantidad", "Hourly rate ($)", "QTY"])
def test_is_amount_box(label: str):
    assert is_amount_box(_box(label)) is True


@pytest.mark.parametrize("label", ["Message", "Priceless ideas", "Phone", ""])
def test_is_not_an_amount_box(label: str):
    assert is_amount_box(_box(label)) is False


def test_an_amount_box_is_a_plain_text_box():
    assert is_amount_box(_t("Place bid")) is False                               # a button
    assert is_amount_box(_box("Amount", secret_field=True)) is False             # a secret box is never typed in
    assert is_amount_box(_box("Amount", card_field="number")) is False
    assert is_amount_box(_box("Amount", read_only=True)) is False


def test_an_amount_box_is_named_by_the_words_inside_too():
    assert is_amount_box(_box("field-3", visible_text="Your bid")) is True


# -- the text typed there -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["550", "$25", "1.234,56 €", "25 EUR", "usd 30", " 7 ", "US$12", "12,5"])
def test_is_number_text(text: str):
    assert is_number_text(text) is True


@pytest.mark.parametrize("text", [
    "612 345 678 ext", "ana@x.es", "", "   ", "$", ".,", "€5$", "EUR 5 USD", "12345678901234567", "+34 612 345 678",
    "5 euros now", "12-34", "1e5",
])
def test_is_not_number_text(text: str):
    assert is_number_text(text) is False


def test_number_text_is_capped():
    assert is_number_text("1" * NUMBER_TEXT_MAX) is True
    assert is_number_text("1" * (NUMBER_TEXT_MAX + 1)) is False
