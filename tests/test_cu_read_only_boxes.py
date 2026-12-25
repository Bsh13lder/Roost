"""Boxes the page fills in itself (Gigs, 2026-12-07): Upwork's "Freelancer Service Fee" and "You'll Receive" boxes
follow the Bid. A look said nothing about them, so the bot kept trying to type into the fee box. A disabled or
read-only box is now marked in a look with what it holds, shown in the picture, and never typed into."""

from __future__ import annotations

import html

from roost.computer_use.look import summary_text
from roost.computer_use.models import Box
from roost.computer_use.resolve import _refusal_for, _type_refusal
from roost.computer_use.texts import READ_ONLY_TEXT
from roost.desk import PageText
from roost.desk.fake_cu import fake_target
from roost.desk.page_targets import target_from_ax

_BOX = Box(390, 1060, 190, 28)


def _ax(*props: dict, value: str = "") -> dict:
    node = {"role": {"value": "textbox"}, "name": {"value": "Freelancer Service Fee"}, "backendDOMNodeId": 9,
            "properties": list(props)}
    if value:
        node["value"] = {"value": value}
    return node


def _input(**extra) -> dict:
    return {"tag": "input", "input_type": "text", **extra}


def test_a_disabled_or_read_only_box_is_marked_with_what_it_holds():
    for prop in ({"name": "disabled", "value": {"value": True}}, {"name": "readonly", "value": {"value": True}}):
        target = target_from_ax(_ax(prop, value="-$35.00"), _BOX, _input())
        assert target.read_only and target.page_value == "-$35.00"


def test_a_box_you_type_in_shows_no_value():
    target = target_from_ax(_ax(value="350"), _BOX, _input())
    assert not target.read_only and target.page_value == ""


def test_a_read_only_secret_box_never_shows_its_value():
    prop = {"name": "readonly", "value": {"value": True}}
    target = target_from_ax(_ax(prop, value="hunter2"), _BOX, _input(input_type="password"))
    assert target.read_only and target.page_value == ""


def test_a_look_says_the_page_fills_it_in_and_what_it_holds():
    bid = fake_target("field", "Bid", 490, 1008)
    fee = fake_target("field", "Freelancer Service Fee", 490, 1072, read_only=True, page_value="-$35.00")
    facts = PageText(url="u", title="t", text="", truncated=False)
    text = html.unescape(summary_text("u", "t", "ready", [bid, fee], facts, {}, "", ()))
    assert 'field "Freelancer Service Fee" at (560, 1090) · filled in by the page: "-$35.00"' in text
    assert "don't type here" in text
    assert "filled in by the page" not in text.split("\n")[[i for i, line in enumerate(text.split("\n"))
                                                            if '"Bid"' in line][0]]


def test_typing_into_a_read_only_box_is_refused_with_why():
    fee = fake_target("field", "Freelancer Service Fee", 490, 1072, read_only=True, page_value="-$35.00")
    assert _type_refusal(fee) == READ_ONLY_TEXT and "fills it in" in READ_ONLY_TEXT
    assert _refusal_for(fee) == ""          # a click still works: a read-only box may open a date picker
