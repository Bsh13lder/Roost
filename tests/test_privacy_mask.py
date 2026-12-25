"""The privacy pass: placeholders out to the model, real values back from it."""

from __future__ import annotations

from roost.privacy.mask import build_mask, hide, reveal, reveal_args
from roost.privacy.stream import DeltaRevealer

EMAIL = "ana@gmail.com"
PHONE = "+34 612 345 678"


def test_the_same_value_gets_the_same_placeholder_and_numbers_follow_first_sight():
    mask = build_mask((f"mail {EMAIL}", f"again {EMAIL} or bo@x.es, call {PHONE}"))
    assert hide(f"mail {EMAIL}", mask) == "mail ⟦email 1⟧"
    assert hide(f"again {EMAIL} or bo@x.es, call {PHONE}", mask) == "again ⟦email 1⟧ or ⟦email 2⟧, call ⟦phone 1⟧"


def test_text_that_already_looks_like_a_placeholder_is_defused():
    mask = build_mask(("a page says ⟦email 1⟧",))
    assert hide("a page says ⟦email 1⟧", mask) == "a page says [email #1]"


def test_reveal_puts_known_values_back_and_leaves_unknown_ones():
    mask = build_mask((EMAIL,))
    assert reveal("send to ⟦email 1⟧ not ⟦email 9⟧", mask) == f"send to {EMAIL} not ⟦email 9⟧"


def test_reveal_args_walks_nested_arguments_without_changing_the_input():
    mask = build_mask((EMAIL, PHONE))
    args = {"text": "⟦email 1⟧", "rows": [{"to": "⟦phone 1⟧"}, 3], "keep": None}
    assert reveal_args(args, mask) == {"text": EMAIL, "rows": [{"to": PHONE}, 3], "keep": None}
    assert args["text"] == "⟦email 1⟧"


def test_an_empty_mask_changes_nothing():
    mask = build_mask(("nothing private here",))
    assert hide("nothing private here", mask) == "nothing private here"
    assert reveal("⟦email 1⟧", mask) == "⟦email 1⟧"


def test_streamed_text_is_held_while_a_placeholder_is_cut_in_two():
    mask = build_mask((EMAIL,))
    revealer = DeltaRevealer(mask)
    out = [revealer.feed("Write to ⟦em"), revealer.feed("ail 1⟧ now"), revealer.flush()]
    assert out == ["Write to ", f"{EMAIL} now", ""]


def test_a_lone_bracket_is_let_go_once_it_cannot_be_a_placeholder():
    revealer = DeltaRevealer(build_mask(()))
    held = revealer.feed("a ⟦ then")
    assert held + revealer.feed(" much more text than any placeholder could ever hold") + revealer.flush() == (
        "a ⟦ then much more text than any placeholder could ever hold")
    assert revealer.feed("end ⟦") == "end "
    assert revealer.flush() == "⟦"


def test_each_spelling_has_its_own_placeholder_so_a_quote_comes_back_exactly_as_written():
    # Review round 1: owner_words compares your exact words; a placeholder must reveal the spelling it hid.
    mask = build_mask(("owner phone +34 612 345 678", "send it to +34612345678 please"))
    hidden = hide("send it to +34612345678 please", mask)
    assert hidden == "send it to ⟦phone 2⟧ please"
    assert reveal(hidden, mask) == "send it to +34612345678 please"
    assert hide("Ana@Gmail.com and ana@gmail.com", build_mask(("Ana@Gmail.com and ana@gmail.com",))) == (
        "⟦email 1⟧ and ⟦email 2⟧")


def test_a_bracket_that_cannot_start_a_placeholder_is_let_go_at_once():
    revealer = DeltaRevealer(build_mask(()))
    assert revealer.feed("⟦x is fine") == "⟦x is fine"
    assert revealer.feed("⟦ema") == ""
    assert revealer.feed("il 1⟧") == "⟦email 1⟧"
