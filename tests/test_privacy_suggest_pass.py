"""The name finder only suggests: its finds never change what is hidden, and they go to ``suggest``; a listed
name's note tells the bot who a placeholder is (docs/plans/2026-12-19-roost-names-you-choose, Task 2)."""

from __future__ import annotations

import logging

import pytest

from roost.llm.types import ChatTurn, ModelRequest, PrivacyScope, TextDelta, TurnDone
from roost.privacy.constants import NOTES_LINE_LEAD
from roost.privacy.detect import Found
from roost.privacy.mask import Mask
from roost.privacy.model import PrivateModel
from roost.privacy.names import ListedName
from roost.privacy.sources import StorePrivacySources
from roost.privacy import suggest_turns

SCOPE = PrivacyScope("u1", "t1")


@pytest.fixture(autouse=True)
def _fresh_turns():
    suggest_turns.forget_all()
    yield
    suggest_turns.forget_all()
LAWYER = ListedName("n1", "person", "María López", ("Mari",), note="the user's lawyer")
CAFE = ListedName("n2", "business", "Café Sol", ())


class Recorder:
    def __init__(self):
        self.requests: list[ModelRequest] = []

    async def stream(self, request):
        self.requests.append(request)
        yield TextDelta("ok")
        yield TurnDone("end_turn")


class Detector:
    def __init__(self, names):
        self.names = names

    def find(self, text):
        return tuple(Found(kind, text.find(value), text.find(value) + len(value), value)
                     for value, kind in self.names.items() if value in text)


class Broken:
    def find(self, text):
        raise RuntimeError(f"onnx failed on {text}")


class Sources:
    def __init__(self, names=(LAWYER, CAFE), detector=None, maps=None, suggest_fails=False):
        self.listed = names
        self.found = detector
        self.maps = {} if maps is None else maps
        self.suggested: list[tuple[str, tuple]] = []
        self.suggest_fails = suggest_fails

    async def names(self, user_id):
        return self.listed

    async def thread_map(self, user_id, thread_id):
        return self.maps.get((user_id, thread_id), Mask())

    async def save_map(self, user_id, thread_id, mask):
        self.maps[(user_id, thread_id)] = mask

    async def detector(self, user_id):
        return self.found

    async def suggest(self, user_id, finds):
        if self.suggest_fails:
            raise RuntimeError("database is locked: Ana Ruiz")
        self.suggested.append((user_id, tuple(finds)))


def request(text, system="s"):
    return ModelRequest(system=system, turns=(ChatTurn("user", text),), tools=(), model="m", privacy=SCOPE)


async def run(sources, req):
    inner = Recorder()
    events = [event async for event in PrivateModel(inner, sources=lambda: sources).stream(req)]
    return inner.requests[0], events


async def test_a_model_found_name_is_not_hidden_but_suggested():
    sources = Sources(detector=Detector({"Ana Ruiz": "person", "Calle del Pez 7": "address"}))
    sent, _ = await run(sources, request("Ask Ana Ruiz and Mari"))
    assert sent.turns[0].text == "Ask Ana Ruiz and ⟦person 1⟧"
    assert sources.suggested == [("u1", (("person", "Ana Ruiz"),))]
    assert sources.maps[("u1", "t1")].found == ()


async def test_a_listed_name_is_never_suggested():
    sources = Sources(detector=Detector({"María López": "person"}))
    await run(sources, request("Ask María López"))
    assert sources.suggested == []


async def test_old_found_entries_still_reveal_but_no_longer_hide():
    old = Mask((("person:ana ruiz", "⟦person 1⟧"),), (("⟦person 1⟧", "Ana Ruiz"),), found=("person:ana ruiz",))
    sources = Sources(names=(), detector=Detector({}), maps={("u1", "t1"): old})

    class Echo(Recorder):
        async def stream(self, request):
            self.requests.append(request)
            yield TextDelta("Earlier: ⟦person 1⟧ and [person 1].")
            yield TurnDone("end_turn")

    echo = Echo()
    events = [e async for e in PrivateModel(echo, sources=lambda: sources).stream(request("Ana Ruiz again"))]
    assert echo.requests[0].turns[0].text == "Ana Ruiz again"
    # the canonical placeholder reveals from the chat's whole map; a look-alike only for what this request gave
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Earlier: Ana Ruiz and [person 1]."
    assert sources.maps[("u1", "t1")].found == ("person:ana ruiz",)


async def test_a_note_adds_one_line_naming_the_placeholder():
    sent, _ = await run(Sources(), request("Write to Mari about Café Sol"))
    assert sent.system == f"s\n\n{NOTES_LINE_LEAD}⟦person 1⟧ is the user's lawyer"
    assert NOTES_LINE_LEAD == "Who the hidden names are: "


async def test_no_line_without_a_note_or_when_the_name_is_absent():
    sent, _ = await run(Sources(), request("Write to Café Sol"))
    assert sent.system == "s"
    plain = ListedName("n1", "person", "María López", ())
    sent, _ = await run(Sources(names=(plain,)), request("Write to María López"))
    assert sent.system == "s"


async def test_a_note_cannot_carry_a_private_value():
    noted = ListedName("n1", "person", "María López", (), note="works at Café Sol")
    sent, _ = await run(Sources(names=(noted, CAFE)), request("Write to María López"))
    assert sent.system.endswith(f"{NOTES_LINE_LEAD}⟦person 1⟧ is works at ⟦business 1⟧")
    assert "Café" not in sent.system


async def test_a_broken_finder_gives_no_suggestions_and_the_call_runs(caplog):
    caplog.set_level(logging.WARNING)
    sources = Sources(detector=Broken())
    sent, events = await run(sources, request("Ask Ana Ruiz"))
    assert sent.turns[0].text == "Ask Ana Ruiz"
    assert sources.suggested == []
    assert any(isinstance(e, TextDelta) and e.text == "ok" for e in events)


async def test_a_failing_suggest_never_stops_the_call(caplog):
    caplog.set_level(logging.WARNING)
    sources = Sources(detector=Detector({"Ana Ruiz": "person"}), suggest_fails=True)
    _, events = await run(sources, request("Ask Ana Ruiz"))
    assert any(isinstance(e, TextDelta) and e.text == "ok" for e in events)
    assert caplog.records and all("Ana" not in r.getMessage() for r in caplog.records)
    assert all(r.exc_info is None for r in caplog.records)


async def test_store_sources_pass_finds_to_the_suggestion_store():
    class Store:
        async def list(self, user_id):
            return ()

    class Suggestions:
        def __init__(self):
            self.got = []

        async def suggest(self, user_id, finds):
            self.got.append((user_id, tuple(finds)))

    suggestions = Suggestions()
    sources = StorePrivacySources(Store(), suggestions=suggestions)
    await sources.suggest("u", [("person", "Ana")])
    assert suggestions.got == [("u", (("person", "Ana"),))]
    await StorePrivacySources(Store()).suggest("u", [("person", "Ana")])   # none installed: nothing happens


# Fix round 1: a name is suggested once per message of yours, never again on each model step.


def steps(*texts):
    """A request whose turns are these, user and assistant turns alternating from the user."""
    roles = ("user", "assistant")
    turns = tuple(ChatTurn(roles[index % 2], text) for index, text in enumerate(texts))
    return ModelRequest(system="s", turns=turns, tools=(), model="m", privacy=SCOPE)


async def test_two_steps_of_one_run_suggest_once():
    sources = Sources(detector=Detector({"Ana Ruiz": "person"}))
    await run(sources, steps("Ask Ana Ruiz"))
    await run(sources, steps("Ask Ana Ruiz", "On it"))   # the next step: same newest message of yours
    assert sources.suggested == [("u1", (("person", "Ana Ruiz"),))]


async def test_a_new_message_with_the_same_name_suggests_again():
    sources = Sources(detector=Detector({"Ana Ruiz": "person"}))
    await run(sources, steps("Ask Ana Ruiz"))
    await run(sources, steps("Ask Ana Ruiz", "Done", "Tell Ana Ruiz thanks"))
    assert [finds for _, finds in sources.suggested] == [(("person", "Ana Ruiz"),)] * 2


async def test_a_name_only_in_older_turns_is_not_suggested_again():
    sources = Sources(detector=Detector({"Ana Ruiz": "person"}))
    await run(sources, steps("Ask Ana Ruiz"))
    await run(sources, steps("Ask Ana Ruiz", "Done", "Thanks, all good"))
    assert len(sources.suggested) == 1


async def test_no_finds_means_no_suggest_call():
    sources = Sources(detector=Detector({}))
    await run(sources, steps("Hello there"))
    assert sources.suggested == []


# Fix round 2: only your own messages count (never a tool result), and a turn is kept only once it was suggested.


async def test_tool_results_after_your_message_never_suggest_again():
    sources = Sources(detector=Detector({"Ana Ruiz": "person"}))
    first = steps("Ask Ana Ruiz")
    await run(sources, first)
    for step in range(1, 4):
        tools = tuple(ChatTurn("tool", f"notes {n}: Ana Ruiz", f"c{n}", "mac_read") for n in range(step))
        await run(sources, ModelRequest(system="s", turns=(*first.turns, *tools), tools=(), model="m", privacy=SCOPE))
    assert len(sources.suggested) == 1


async def test_finder_off_then_on_suggests_once_after_it_is_on():
    off = Sources(detector=None)
    await run(off, steps("Ask Ana Ruiz"))
    on = Sources(detector=Detector({"Ana Ruiz": "person"}))
    await run(on, steps("Ask Ana Ruiz", "On it"))
    await run(on, steps("Ask Ana Ruiz", "On it", "Done"))
    assert on.suggested == [("u1", (("person", "Ana Ruiz"),))]


async def test_a_failed_suggest_or_finder_leaves_the_message_to_try_again():
    failing = Sources(detector=Detector({"Ana Ruiz": "person"}), suggest_fails=True)
    await run(failing, steps("Ask Ana Ruiz"))
    await run(Sources(detector=Broken()), steps("Ask Ana Ruiz", "On it"))
    later = Sources(detector=Detector({"Ana Ruiz": "person"}))
    await run(later, steps("Ask Ana Ruiz", "On it"))
    assert later.suggested == [("u1", (("person", "Ana Ruiz"),))]
