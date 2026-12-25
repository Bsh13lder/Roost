"""A control that only opens a list to pick from (Gigs, 2026-12-07): Upwork's Connects bundle picker, a button whose
aria-label is "Select the amount to buy" and whose own words are "10 for $1.50", asked as a payment, and then
"Buy Connects" asked again: two cards for one purchase. Opening a list sends nothing; the option picked and the
button that buys are judged on their own, so the purchase asks once."""

from __future__ import annotations

from typing import Any

import pytest

from roost.approvals.floor import floor_of
from roost.computer_use.commit_words import commit_class
from roost.computer_use.models import ActResolution, Box, PageTarget, resolution_from_json, resolution_to_json
from roost.desk.page_targets import target_from_ax


def _t(text: str, kind: str = "button", **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=1, kind=kind, text=text, tag="button", input_type="", box=Box(0, 0, 50, 20), form_method="",
        form_submit_text="", is_form_submit=False, link_host="", in_dialog="", in_consent=False,
        cross_origin_frame=False, editable=False, secret_field=False, searchish=False, expands=True,
    )
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _picker(**over: object) -> PageTarget:
    fields: dict[str, object] = dict(visible_text="10 for $1.50", money="currency", money_amount="$1.50",
                                     opens_list=True)
    fields.update(over)
    return _t("Select the amount to buy", **fields)


def _ax(role: str, name: str, popup: Any = None, expanded: Any = None) -> dict:
    props = []
    if popup is not None:
        props.append({"name": "hasPopup", "value": {"type": "token", "value": popup}})
    if expanded is not None:
        props.append({"name": "expanded", "value": {"type": "boolean", "value": expanded}})
    return {"role": {"value": role}, "name": {"value": name}, "backendDOMNodeId": 9, "properties": props}


def _click(target: PageTarget) -> ActResolution:
    return ActResolution(tool="click", url="https://www.upwork.com/nx/plans/connects/buy", host="www.upwork.com",
                         target=target, point=target.box.center(), covered_by="", nav_host="",
                         commit=commit_class(target))


# -- the page side: which controls open a list -----------------------------------------------------------------

@pytest.mark.parametrize(("role", "popup"), [("button", "listbox"), ("combobox", None), ("combobox", "listbox")])
def test_a_list_opener_is_marked(role, popup):
    target = target_from_ax(_ax(role, "Select the amount to buy", popup, expanded=False), Box(0, 0, 90, 30),
                            {"tag": "div"})
    assert target.opens_list


@pytest.mark.parametrize(("role", "popup"), [("button", None), ("button", "menu"), ("button", "dialog"),
                                             ("button", "true"), ("button", "false")])
def test_a_menu_dialog_or_plain_button_is_no_list_opener(role, popup):
    """A menu button or a dialog opener keeps today's reading: "Buy ▾" that opens a menu still asks."""
    target = target_from_ax(_ax(role, "Buy", popup), Box(0, 0, 90, 30), {"tag": "button"})
    assert not target.opens_list


def test_a_native_select_is_a_list_opener():
    target = target_from_ax(_ax("combobox", "Amount"), Box(0, 0, 90, 30), {"tag": "select"})
    assert target.opens_list


# -- the commit test ---------------------------------------------------------------------------------------------

def test_the_connects_bundle_picker_is_browsing():
    """Gigs, 2026-12-07: its aria-label says "buy" and its value says "$1.50", yet clicking it only opens the list."""
    assert commit_class(_picker()) == "browsing"
    assert commit_class(_picker(), key="Space") == "browsing"
    assert floor_of(_click(_picker())) is None


def test_without_the_list_mark_the_same_words_still_ask():
    """Today's reading stays for any other button: the fix is the list opener, not the words."""
    assert commit_class(_picker(opens_list=False)) == "spend"


def test_a_list_opener_whose_own_words_pay_still_spends():
    """A page may call a pay button a combobox: its own words saying a core paying word still ask."""
    assert commit_class(_t("Buy now", opens_list=True)) == "spend"
    assert commit_class(_t("Choose", visible_text="Pay $5", opens_list=True)) == "spend"


def test_a_list_opener_that_sends_its_form_is_judged_as_before():
    submit = _t("Continue", opens_list=True, is_form_submit=True, form_method="post")
    assert commit_class(submit) == "submit"
    card_form = _t("Select the amount to buy", visible_text="10 for $1.50", opens_list=True, is_form_submit=True,
                   form_method="post", money="card")
    assert commit_class(card_form) == "spend"


def test_an_option_in_the_list_and_the_buy_button_are_judged_on_their_own():
    option = _t("100 for $15.00", kind="option", tag="div", expands=False, money="currency", money_amount="$15.00")
    assert commit_class(option) == "browsing"
    assert commit_class(_t("Buy Connects", expands=False)) == "spend"      # the one card for the purchase


def test_an_old_stored_act_without_the_mark_still_reads():
    data = resolution_to_json(_click(_t("Send", expands=False)))
    data["target"] = {k: v for k, v in data["target"].items() if k != "opens_list"}
    assert resolution_from_json(data).target.opens_list is False
