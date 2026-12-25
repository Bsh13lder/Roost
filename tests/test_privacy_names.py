from roost.privacy.constants import NAME_KINDS, PRIVATE_KINDS
from roost.privacy.names import ListedName, find_listed, fold

MARIA = ListedName(id="1", kind="person", name="María", variants=())


def _values(text, names):
    return [(f.kind, f.value, text[f.start:f.end]) for f in find_listed(text, names)]


def test_kinds():
    assert PRIVATE_KINDS == ("email", "iban", "card", "id", "phone", "address", "business", "person")
    assert NAME_KINDS == frozenset({"person", "business", "address"})


def test_fold_strips_accents_and_case():
    assert fold("MARÍA") == "maria"


def test_listed_name_hides_any_case_and_accent():
    for text in ("maria", "MARÍA", "María's", "Marías"):
        found = find_listed(f"hola {text} ok", (MARIA,))
        assert len(found) == 1, text
        assert found[0].kind == "person" and found[0].value == "María"
        assert found[0].start == 5 and found[0].end == 5 + 5


def test_listed_name_respects_word_edges():
    rosa = ListedName(id="2", kind="person", name="Rosa", variants=())
    ana = ListedName(id="3", kind="person", name="Ana", variants=())
    assert find_listed("Banana", (ana,)) == ()
    assert find_listed("rosado", (rosa,)) == ()
    assert len(find_listed("la camisa rosa", (rosa,))) == 1


def test_full_name_and_variants():
    entry = ListedName(id="1", kind="person", name="María López", variants=("Mari",))
    for text in ("María López", "maría lópez", "Mari"):
        found = find_listed(text, (entry,))
        assert [(f.value, f.start, f.end) for f in found] == [("María López", 0, len(text))]
    both = (entry, MARIA)
    found = find_listed("Maria Lopez y María", both)
    assert [f.value for f in found] == ["María López", "María"]


def test_business_kind_and_empty():
    biz = ListedName(id="9", kind="business", name="Acme S.L.", variants=())
    assert _values("pay Acme S.L. now", (biz,)) == [("business", "Acme S.L.", "Acme S.L.")]
    assert find_listed("anything", ()) == ()
