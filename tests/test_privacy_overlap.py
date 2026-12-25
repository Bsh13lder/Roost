"""Private names, final review fix 2: a listed name wins any overlap, so no part of it goes out next to a placeholder
(design §2.1: "Names you list are always hidden")."""

from __future__ import annotations

from typing import AsyncIterator

from roost.llm.types import ChatTurn, ModelEvent, ModelRequest, PrivacyScope, TurnDone
from roost.privacy.addresses import find_addresses
from roost.privacy.detect import Found, find_private
from roost.privacy.mask import build_mask, hide
from roost.privacy.model import PrivateModel
from roost.privacy.names import ListedName, find_listed

ANA = ListedName("n1", "person", "Ana García", ())
ES_TEXT = "Envíalo a Calle Mayor 12, 28012 Ana García lo recoge"


def _listed(text: str) -> tuple[Found, ...]:
    return find_listed(text, (ANA,))


def _model_find(value: str):
    def find(text: str) -> tuple[Found, ...]:
        at = text.find(value)
        return () if at < 0 else (Found("person", at, at + len(value), value),)
    return find


def test_an_address_tail_never_swallows_a_listed_name():
    found = find_private(ES_TEXT, (find_addresses,), strong=(_listed,))
    assert [(f.kind, f.value) for f in found] == [("address", "Calle Mayor 12, 28012"), ("person", "Ana García")]
    mask = build_mask((ES_TEXT,), extra=(find_addresses,), strong=(_listed,))
    assert hide(ES_TEXT, mask, (find_addresses,), (_listed,)) == "Envíalo a ⟦address 1⟧ ⟦person 1⟧ lo recoge"


def test_a_detector_span_that_starts_before_a_listed_name_is_trimmed():
    text = "Dile a Marta Ana García que venga"
    found = find_private(text, (_model_find("Marta Ana"),), strong=(_listed,))
    assert [(f.kind, f.value) for f in found] == [("person", "Marta"), ("person", "Ana García")]


def test_a_span_that_holds_the_whole_listed_name_still_wins():
    text = "write to ana.garcia@mail.com today"
    ana_mail = ListedName("n2", "person", "garcia", ())
    found = find_private(text, (), strong=(lambda t: find_listed(t, (ana_mail,)),))
    assert [(f.kind, f.value) for f in found] == [("email", "ana.garcia@mail.com")]


class Recorder:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TurnDone("end_turn")


class Sources:
    async def names(self, user_id):
        return (ANA,)

    async def thread_map(self, user_id, thread_id):
        from roost.privacy.mask import Mask
        return Mask()

    async def save_map(self, user_id, thread_id, mask):
        return None

    async def detector(self, user_id):
        return None


async def test_the_model_never_reads_part_of_a_listed_name():
    inner = Recorder()
    request = ModelRequest(system="s", turns=(ChatTurn("user", ES_TEXT),), tools=(), model="m",
                           privacy=PrivacyScope("u1", "t1"))
    async for _ in PrivateModel(inner, sources=lambda: Sources()).stream(request):
        pass
    sent = inner.requests[0].turns[0].text
    assert "García" not in sent and "Ana" not in sent
    assert sent == "Envíalo a ⟦address 1⟧ ⟦person 1⟧ lo recoge"
