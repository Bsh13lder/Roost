"""Look-alike placeholders: a code the model writes with other brackets ("[person 30]") still shows the real name,
but only when the real ⟦person 30⟧ is in the mask (docs/plans/2026-12-19-roost-names-you-choose, Task 2)."""

from __future__ import annotations

import pytest

from roost.llm.types import ChatTurn, ModelRequest, PrivacyScope, TextDelta, ToolCallRequested, TurnDone
from roost.privacy.constants import LOOKALIKE_CLOSES, LOOKALIKE_OPENS, PRIVATE_KINDS
from roost.privacy.mask import Mask, reveal, reveal_args
from roost.privacy.model import PrivateModel
from roost.privacy.names import ListedName
from roost.privacy.stream import DeltaRevealer, could_be_placeholder

MASK = Mask((("person:ana ruiz", "⟦person 3⟧"),), (("⟦person 3⟧", "Ana Ruiz"),))


@pytest.mark.parametrize("code", ["⟦person 3⟧", "[person 3]", "【person 3】", "〔person 3〕", "⟦person 3]",
                                  "[person 3⟧"])
def test_every_bracket_form_reveals(code):
    assert reveal(f"Call {code} today", MASK) == "Call Ana Ruiz today"


def test_an_unknown_lookalike_stays_as_written():
    assert reveal("Call [person 4] and [link 3]", MASK) == "Call [person 4] and [link 3]"


def test_constants_pair_up():
    assert LOOKALIKE_OPENS == ("[", "【", "〔", "⟦") and LOOKALIKE_CLOSES == ("]", "】", "〕", "⟧")


@pytest.mark.parametrize("kind", PRIVATE_KINDS)
def test_every_kind_reveals(kind):
    mask = Mask(((f"{kind}:x", f"⟦{kind} 1⟧"),), ((f"⟦{kind} 1⟧", "VALUE"),))
    assert reveal(f"a [{kind} 1] b", mask) == "a VALUE b"


def test_tool_arguments_reveal_lookalikes():
    assert reveal_args({"title": "Call [person 3]", "tags": ["【person 3】"]}, MASK) == {
        "title": "Call Ana Ruiz", "tags": ["Ana Ruiz"]}


def test_streaming_holds_a_lookalike_cut_across_chunks():
    revealer = DeltaRevealer(MASK)
    shown = revealer.feed("Hi [pers") + revealer.feed("on 3] hi") + revealer.flush()
    assert shown == "Hi Ana Ruiz hi"


def test_streaming_lets_ordinary_brackets_through():
    revealer = DeltaRevealer(MASK)
    assert revealer.feed("See [the link](x)") == "See [the link](x)"
    assert could_be_placeholder("【pe") and not could_be_placeholder("[li")


class _Recorder:
    def __init__(self, events):
        self.events = tuple(events)
        self.requests: list[ModelRequest] = []

    async def stream(self, request):
        self.requests.append(request)
        for event in self.events:
            yield event


class _Sources:
    async def names(self, user_id):
        return (ListedName("n1", "person", "Ana Ruiz", ()),)

    async def thread_map(self, user_id, thread_id):
        return Mask()

    async def save_map(self, user_id, thread_id, mask):
        return None

    async def detector(self, user_id):
        return None


async def test_page_text_is_defused_but_the_models_lookalike_reveals():
    inner = _Recorder([TextDelta("Done for [person 1]."),
                       ToolCallRequested("c1", "add_task", {"title": "Call [person 1]"}), TurnDone("end_turn")])
    turns = (ChatTurn("user", "Call Ana Ruiz"),
             ChatTurn("tool", '<untrusted_page url="u">⟦person 1⟧ is here</untrusted_page>', "c1", "read_text"))
    req = ModelRequest(system="s", turns=turns, tools=(), model="m", privacy=PrivacyScope("u1", "t1"))
    events = [event async for event in PrivateModel(inner, sources=lambda: _Sources()).stream(req)]
    assert inner.requests[0].turns[1].text == '<untrusted_page url="u">[person #1] is here</untrusted_page>'
    assert inner.requests[0].turns[0].text == "Call ⟦person 1⟧"
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Done for Ana Ruiz."
    assert [e.arguments for e in events if isinstance(e, ToolCallRequested)] == [{"title": "Call Ana Ruiz"}]


def test_a_lookalike_as_markdown_link_text_keeps_its_brackets():
    assert reveal("[person 3](https://a) and ⟦person 3⟧(x)", MASK) == "[person 3](https://a) and Ana Ruiz(x)"


def test_streaming_waits_one_character_after_a_lookalike():
    revealer = DeltaRevealer(MASK)
    shown = revealer.feed("See [person 3]") + revealer.feed("(https://a) or [person 3]") + revealer.feed(" ok")
    assert shown + revealer.flush() == "See [person 3](https://a) or Ana Ruiz ok"
