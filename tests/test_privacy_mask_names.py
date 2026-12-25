from roost.privacy.detect import find_private
from roost.privacy.mask import Mask, build_mask, hide, reveal
from roost.privacy.names import ListedName, find_listed
from roost.privacy.stream import DeltaRevealer

ANA = ListedName("1", "person", "Ana", ())
LUIS = ListedName("2", "person", "Luis", ())
MARIA = ListedName("3", "person", "María López", ("maria.lopez",))
CAFE = ListedName("4", "business", "Café Sol", ())


def finder(*names):
    return lambda text: find_listed(text, names)


def test_same_person_one_placeholder_any_spelling():
    mask = build_mask(["ANA called", "ana again", "Ana's car"], extra=(finder(ANA),))
    assert [p for p, _ in mask.by_placeholder] == ["⟦person 1⟧"]
    assert hide("ANA and ana", mask, (finder(ANA),)) == "⟦person 1⟧ and ⟦person 1⟧"


def test_email_wins_over_name_inside_it():
    text = "write maria.lopez@cafe.es"
    assert [f.kind for f in find_private(text, (finder(MARIA),))] == ["email"]
    mask = build_mask([text], extra=(finder(MARIA),))
    assert [p for p, _ in mask.by_placeholder] == ["⟦email 1⟧"]
    assert hide(text, mask, (finder(MARIA),)) == "write ⟦email 1⟧"


def test_start_map_keeps_numbers():
    start = build_mask(["Ana"], extra=(finder(ANA),))
    mask = build_mask(["Luis met Ana"], extra=(finder(ANA, LUIS),), start=start)
    assert dict(mask.by_placeholder) == {"⟦person 1⟧": "Ana", "⟦person 2⟧": "Luis"}
    assert hide("Luis met Ana", mask, (finder(ANA, LUIS),)) == "⟦person 2⟧ met ⟦person 1⟧"


def test_hide_known_name_in_text_where_not_first_found():
    mask = build_mask(["Ana"], extra=(finder(ANA),))
    assert hide("hello ANA", mask) == "hello ⟦person 1⟧"


def test_find_in_gates_only_model_extra():
    model = finder(LUIS)
    mask = build_mask(["Luis", "Luis"], extra=(finder(ANA),), model_extra=(model,), find_in=lambda i: i == 1)
    assert dict(mask.by_placeholder) == {"⟦person 1⟧": "Luis"}
    none = build_mask(["Ana Luis"], extra=(finder(ANA),), model_extra=(model,), find_in=lambda i: False)
    assert dict(none.by_placeholder) == {"⟦person 1⟧": "Ana"}


def test_values_of():
    mask = build_mask(["Ana at Café Sol, a@b.es"], extra=(finder(ANA, CAFE),))
    assert mask.values_of(frozenset({"person", "business"})) == ("Ana", "Café Sol")
    assert Mask().values_of(frozenset({"person"})) == ()


def test_stream_holds_business_and_address():
    mask = Mask((("x", "y"),), (("⟦business 2⟧", "Café Sol"), ("⟦address 1⟧", "Calle Mayor 3")))
    revealer = DeltaRevealer(mask)
    assert revealer.feed("at ⟦busin") == "at "
    assert revealer.feed("ess 2⟧ now") == "Café Sol now"
    assert revealer.feed("⟦addr") == ""
    assert revealer.feed("ess 1⟧") == "Calle Mayor 3"


def test_reveal_names_canonical():
    mask = build_mask(["MARIA LOPEZ"], extra=(finder(MARIA),))
    assert reveal("hi ⟦person 1⟧", mask) == "hi María López"
