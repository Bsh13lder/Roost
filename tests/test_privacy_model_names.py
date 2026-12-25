"""Private names: with a ``PrivacyScope`` the privacy pass hides the user's listed names and street addresses, keeps
one placeholder map per chat, and still gives the caller and the tools the real values."""

from __future__ import annotations

import logging
from types import SimpleNamespace

from roost.llm.types import ChatTurn, ModelRequest, PrivacyScope, TextDelta, ToolCallRequested, TurnDone
from roost.privacy import sources as privacy_sources
from roost.privacy.detect import Found
from roost.privacy.mask import Mask
from roost.privacy.model import PrivateModel
from roost.privacy.names import ListedName
from roost.privacy.own_text import own_text_flags, own_part_finder

MARIA = ListedName("n1", "person", "María López", ("Mari",))
CAFE = ListedName("n2", "business", "Café Sol", ())
ADDRESS = "Calle Mayor 12"
SCOPE = PrivacyScope("u1", "t1")


class Recorder:
    def __init__(self, events=()):
        self.events = tuple(events)
        self.requests: list[ModelRequest] = []

    async def stream(self, request):
        self.requests.append(request)
        for event in self.events:
            yield event


class FakeDetector:
    def __init__(self, names: dict[str, str]):
        self.names = names
        self.seen: list[str] = []

    def find(self, text: str) -> tuple[Found, ...]:
        self.seen.append(text)
        found = []
        for value, kind in self.names.items():
            at = text.find(value)
            if at >= 0:
                found.append(Found(kind, at, at + len(value), value))
        return tuple(found)


class FakeSources:
    """Sources kept in memory; ``maps`` can be shared between instances to stand for the database."""

    def __init__(self, names=(MARIA, CAFE), maps=None, detector=None, fail=frozenset()):
        self.listed = tuple(names)
        self.maps: dict[tuple[str, str], Mask] = {} if maps is None else maps
        self.found = detector
        self.fail = fail
        self.saves = 0

    def _maybe_fail(self, what: str) -> None:
        if what in self.fail:
            raise RuntimeError("database is locked: María López")

    async def names(self, user_id):
        self._maybe_fail("names")
        return self.listed

    async def thread_map(self, user_id, thread_id):
        self._maybe_fail("thread_map")
        return self.maps.get((user_id, thread_id), Mask())

    async def save_map(self, user_id, thread_id, mask):
        self._maybe_fail("save_map")
        self.saves += 1
        self.maps[(user_id, thread_id)] = mask

    async def detector(self, user_id):
        self._maybe_fail("detector")
        return self.found


def request(turns, system="You help María López.", scope=SCOPE) -> ModelRequest:
    return ModelRequest(system=system, turns=tuple(turns), tools=(), model="m", privacy=scope)


async def collect(model, req):
    return [event async for event in model.stream(req)]


def sent_text(req: ModelRequest) -> str:
    return req.system + "\n".join(turn.text for turn in req.turns)


async def test_listed_name_never_reaches_model():
    inner = Recorder([TurnDone("end_turn")])
    turns = (
        ChatTurn("user", f"Book a table for maría lópez at {ADDRESS}, 3ºB"),
        ChatTurn("tool", "notes.txt: Mari's order for Café Sol", "c1", "mac_read"),
        ChatTurn("tool", '<untrusted_page url="https://x">Review by MARÍA LÓPEZ</untrusted_page>', "c2", "read_text"),
    )
    await collect(PrivateModel(inner, sources=lambda: FakeSources()), request(turns))
    text = sent_text(inner.requests[0])
    for value in ("María", "maría", "MARÍA", "Mari", "Café Sol", "Calle Mayor"):
        assert value not in text
    assert "⟦person 1⟧" in inner.requests[0].system
    assert "⟦address 1⟧" in inner.requests[0].turns[0].text
    assert "⟦business 1⟧" in inner.requests[0].turns[1].text
    assert "⟦person 1⟧" in inner.requests[0].turns[2].text


async def test_tool_arguments_get_real_names():
    inner = Recorder([TextDelta("Booked for ⟦person"), TextDelta(" 1⟧."),
                      ToolCallRequested("c1", "add_task", {"title": "Call ⟦person 1⟧ at ⟦address 1⟧"}),
                      TurnDone("end_turn")])
    events = await collect(PrivateModel(inner, sources=lambda: FakeSources()),
                           request((ChatTurn("user", f"María López lives at {ADDRESS}"),)))
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    assert text == "Booked for María López."
    calls = [e for e in events if isinstance(e, ToolCallRequested)]
    assert calls[0].arguments == {"title": f"Call María López at {ADDRESS}"}


async def test_thread_map_is_stable_across_requests_and_restarts():
    maps: dict = {}
    first = Recorder([TurnDone("end_turn")])
    await collect(PrivateModel(first, sources=lambda: FakeSources(maps=maps)),
                  request((ChatTurn("user", "Café Sol and María López"),), system="hi"))
    second = Recorder([TurnDone("end_turn")])   # a new instance: a restart, the same stored maps
    await collect(PrivateModel(second, sources=lambda: FakeSources(maps=maps)),
                  request((ChatTurn("user", "Now María López, then Café Sol"),), system="hi"))
    assert first.requests[0].turns[0].text == "⟦business 1⟧ and ⟦person 1⟧"
    assert second.requests[0].turns[0].text == "Now ⟦person 1⟧, then ⟦business 1⟧"
    other = Recorder([TurnDone("end_turn")])
    await collect(PrivateModel(other, sources=lambda: FakeSources(maps=maps)),
                  request((ChatTurn("user", "María López"),), system="hi", scope=PrivacyScope("u1", "t2")))
    assert other.requests[0].turns[0].text == "⟦person 1⟧"   # another chat numbers on its own


async def test_map_is_saved_only_when_it_grew():
    sources = FakeSources()
    for _ in range(2):
        await collect(PrivateModel(Recorder([TurnDone("end_turn")]), sources=lambda: sources),
                      request((ChatTurn("user", "María López"),), system="hi"))
    assert sources.saves == 1


async def test_removed_name_stops_hiding_but_old_placeholders_reveal():
    maps: dict = {}
    await collect(PrivateModel(Recorder([TurnDone("end_turn")]), sources=lambda: FakeSources(maps=maps)),
                  request((ChatTurn("user", "María López and Café Sol"),), system="hi"))
    inner = Recorder([TextDelta("Earlier: ⟦person 1⟧."), TurnDone("end_turn")])
    events = await collect(PrivateModel(inner, sources=lambda: FakeSources(names=(CAFE,), maps=maps)),
                           request((ChatTurn("user", "María López and Café Sol, Ana Ruiz"),), system="hi"))
    assert inner.requests[0].turns[0].text == "María López and ⟦business 1⟧, Ana Ruiz"
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Earlier: María López."


async def test_no_scope_keeps_old_behaviour():
    inner = Recorder([TextDelta("ok"), TurnDone("end_turn")])
    req = request((ChatTurn("user", f"María López at {ADDRESS}, ana@gmail.com"),), scope=None)
    sources = FakeSources()
    await collect(PrivateModel(inner, sources=lambda: sources), req)
    assert inner.requests[0].turns[0].text == f"María López at {ADDRESS}, ⟦email 1⟧"
    assert sources.saves == 0


async def test_no_sources_hides_addresses_only_with_a_scope():
    inner = Recorder([TurnDone("end_turn")])
    await collect(PrivateModel(inner, sources=lambda: None), request((ChatTurn("user", f"María at {ADDRESS}"),)))
    assert inner.requests[0].turns[0].text == "María at ⟦address 1⟧"


async def test_detector_runs_only_on_own_text_outside_pages():
    detector = FakeDetector({"Ana Ruiz": "person"})
    inner = Recorder([TurnDone("end_turn")])
    turns = (
        ChatTurn("user", "Ask Ana Ruiz"),
        ChatTurn("assistant", "Ana Ruiz again"),
        ChatTurn("tool", '<untrusted_page url="u">Ana Ruiz wrote</untrusted_page>', "c1", "read_text"),
    )
    await collect(PrivateModel(inner, sources=lambda: FakeSources(detector=detector)), request(turns, system="s"))
    assert all("Ana Ruiz wrote" not in seen for seen in detector.seen)
    assert "Ana Ruiz again" not in detector.seen
    # names you choose (2026-12-19): a model find is only suggested, never hidden
    assert [t.text for t in inner.requests[0].turns] == [
        "Ask Ana Ruiz", "Ana Ruiz again", '<untrusted_page url="u">Ana Ruiz wrote</untrusted_page>']


async def test_source_failure_is_logged_without_values_and_the_call_goes_on(caplog):
    caplog.set_level(logging.WARNING)
    inner = Recorder([TextDelta("fine"), TurnDone("end_turn")])
    sources = FakeSources(maps={("u1", "t1"): Mask()}, fail=frozenset({"names", "save_map"}))
    events = await collect(PrivateModel(inner, sources=lambda: sources),
                           request((ChatTurn("user", f"María López at {ADDRESS}, ana@gmail.com"),), system="s"))
    assert inner.requests[0].turns[0].text == "María López at ⟦address 1⟧, ⟦email 1⟧"
    assert any(isinstance(e, TextDelta) and e.text == "fine" for e in events)
    assert caplog.records and all("María" not in r.getMessage() and "ana@" not in r.getMessage()
                                  for r in caplog.records)
    assert all(r.exc_info is None for r in caplog.records)   # a traceback could carry a value


def test_own_text_flags():
    req = request((
        ChatTurn("user", "u"), ChatTurn("assistant", "a"), ChatTurn("teammate", "x", tool_name="Scout"),
        ChatTurn("tool", "file", "c1", "mac_read"), ChatTurn("tool", "page", "c2", "fetch_text"),
        ChatTurn("tool", "results", "c3", "web_search"),
    ))
    assert own_text_flags(req) == (True, True, False, False, True, False, False)


def test_own_part_finder_cuts_pages_and_keeps_offsets():
    detector = FakeDetector({"Ana": "person"})
    text = '<untrusted_page url="u">Ana</untrusted_page> Ana'
    found = own_part_finder(detector)(text)
    assert [(f.start, f.end, f.value) for f in found] == [(len(text) - 3, len(text), "Ana")]


def test_install_and_installed():
    sources = FakeSources()
    privacy_sources.install(sources)
    try:
        assert privacy_sources.installed() is sources
    finally:
        privacy_sources.install(None)
    assert privacy_sources.installed() is None


async def test_store_sources_reads_the_store():
    class Store:
        async def list(self, user_id):
            return (MARIA,)

        async def thread_map(self, user_id, thread_id):
            return Mask((("person:x", "⟦person 1⟧"),), (("⟦person 1⟧", "X"),))

        async def save_map(self, user_id, thread_id, mask):
            self.saved = (user_id, thread_id, mask)

    store = Store()
    sources = privacy_sources.StorePrivacySources(store)
    assert await sources.names("u") == (MARIA,)
    assert not (await sources.thread_map("u", "t")).empty
    await sources.save_map("u", "t", Mask())
    assert store.saved == ("u", "t", Mask())
    assert await sources.detector("u") is None


def test_turn_request_carries_scope():
    from roost.talk.turn import _Prepared, _request_for

    prepared = _Prepared(system="sys", tools=(), team=None, outside=False)
    runner = SimpleNamespace(loaded_groups=None)
    history = SimpleNamespace(turns=(ChatTurn("user", "hi"),))
    bot = SimpleNamespace(name="Gigs", effort=None)
    build = _request_for(prepared, runner, history, model_id="m", bot=bot, pictures=(),
                         user_id="u1", thread_id="t1")
    assert build(()).privacy == PrivacyScope("u1", "t1")


async def test_helper_request_carries_parent_scope():
    from roost.helpers.run import run_helper

    inner = Recorder([TextDelta("report"), TurnDone("end_turn")])
    runner = SimpleNamespace(snapshot=lambda: SimpleNamespace(tainted=False, link_scope=SimpleNamespace(
        as_tuple=lambda: ()), sees_records=True))
    await run_helper(task="t", model=inner, model_id="m", tool_runner=runner, tools=(), agent="Gigs/helper-1",
                     privacy=SCOPE)
    assert inner.requests[0].privacy == SCOPE


async def test_worker_request_carries_user_scope():
    from roost.memory.worker import ask_worker

    inner = Recorder([TextDelta("ok"), TurnDone("end_turn")])
    await ask_worker(inner, agent="memory-capture", system="s", text="t", privacy=PrivacyScope("u1"))
    assert inner.requests[0].privacy == PrivacyScope("u1")


async def test_user_scope_hides_names_and_keeps_no_map(caplog):
    caplog.set_level(logging.WARNING)
    sources = FakeSources(fail=frozenset({"detector"}))
    inner = Recorder([TextDelta("Hi ⟦person 1⟧"), TurnDone("end_turn")])
    events = await collect(PrivateModel(inner, sources=lambda: sources),
                           request((ChatTurn("user", "María López"),), system="s", scope=PrivacyScope("u1")))
    assert inner.requests[0].turns[0].text == "⟦person 1⟧"
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Hi María López"
    assert sources.saves == 0 and sources.maps == {}
    assert any("name finder" in r.getMessage() for r in caplog.records)


async def test_a_map_that_fails_to_load_still_hides_the_list(caplog):
    caplog.set_level(logging.WARNING)
    stored = Mask((("person:maria lopez", "⟦person 1⟧"),), (("⟦person 1⟧", "María López"),))
    sources = FakeSources(maps={("u1", "t1"): stored}, fail=frozenset({"thread_map"}))
    inner = Recorder([TurnDone("end_turn")])
    await collect(PrivateModel(inner, sources=lambda: sources), request((ChatTurn("user", "Café Sol"),), system="s"))
    assert inner.requests[0].turns[0].text == "⟦business 1⟧"
    assert sources.saves == 0 and sources.maps == {("u1", "t1"): stored}   # the real map is never replaced
    assert any("placeholder map" in r.getMessage() for r in caplog.records)


async def test_a_reviewer_call_hides_a_listed_name():
    from roost.owner_words.check import OwnerFacts, words_fit

    inner = Recorder([TextDelta("fits"), TurnDone("end_turn")])
    facts = OwnerFacts("send María López the booking", "example.com", "type", "Send", "Hola María López")
    assert await words_fit(PrivateModel(inner, sources=lambda: FakeSources()), facts, privacy=PrivacyScope("u1"))
    sent = inner.requests[0]
    assert sent.privacy == PrivacyScope("u1")
    assert "María" not in sent_text(sent) and "⟦person 1⟧" in sent_text(sent)


def test_gate_checks_name_the_user_for_model_checks():
    from roost.talk.gate_checks import _scoped
    from roost.talk.verdict import GateContext

    ctx = _scoped(GateContext(allowed=frozenset()), "u1")
    assert ctx.privacy == PrivacyScope("u1")
    assert _scoped(ctx, "u2").privacy == PrivacyScope("u1")   # a scope already set is kept


async def test_worker_callers_carry_the_user():
    from roost.teach.draft import make_draft
    from roost.teach.models import TeachStep

    inner = Recorder([TextDelta("{}"), TurnDone("end_turn")])
    step = TeachStep(kind="click", host="shop.example", path="/", title="Shop", role="link", label="Orders")
    await make_draft(inner, (step,), "Reorder", privacy=PrivacyScope("u1"))
    assert inner.requests[0].privacy == PrivacyScope("u1")


class BrokenDetector:
    def find(self, text):
        raise RuntimeError(f"onnx failed on {text}")


async def test_a_failing_detector_never_fails_the_call(caplog):
    caplog.set_level(logging.WARNING)
    inner = Recorder([TextDelta("fine"), TurnDone("end_turn")])
    events = await collect(PrivateModel(inner, sources=lambda: FakeSources(detector=BrokenDetector())),
                           request((ChatTurn("user", "María López and Ana Ruiz, ana@gmail.com"),), system="s"))
    assert inner.requests[0].turns[0].text == "⟦person 1⟧ and Ana Ruiz, ⟦email 1⟧"
    assert any(isinstance(e, TextDelta) and e.text == "fine" for e in events)
    assert caplog.records and all("Ana" not in r.getMessage() and "María" not in r.getMessage()
                                  for r in caplog.records)
    assert all(r.exc_info is None for r in caplog.records)


async def test_a_name_found_earlier_no_longer_hides_but_still_reveals():
    maps: dict = {}
    old = Mask((("person:ana ruiz", "⟦person 1⟧"),), (("⟦person 1⟧", "Ana Ruiz"),), found=("person:ana ruiz",))
    maps[("u1", "t1")] = old
    inner = Recorder([TextDelta("Earlier: ⟦person 1⟧."), TurnDone("end_turn")])
    events = await collect(PrivateModel(inner, sources=lambda: FakeSources(maps=maps, detector=FakeDetector({}))),
                           request((ChatTurn("user", "ok"), ChatTurn("assistant", "Ana Ruiz said yes, María López too")),
                                   system="s"))
    # the old find is not hidden any more; the listed name still is
    assert inner.requests[0].turns[1].text == "Ana Ruiz said yes, ⟦person 2⟧ too"
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Earlier: Ana Ruiz."
    assert maps[("u1", "t1")].found == ("person:ana ruiz",)


async def test_found_names_stop_hiding_when_the_finder_is_off():
    maps: dict = {}
    await collect(PrivateModel(Recorder([TurnDone("end_turn")]),
                               sources=lambda: FakeSources(maps=maps, detector=FakeDetector({"Ana Ruiz": "person"}))),
                  request((ChatTurn("user", "Ask Ana Ruiz"),), system="s"))
    inner = Recorder([TurnDone("end_turn")])
    await collect(PrivateModel(inner, sources=lambda: FakeSources(names=(), maps=maps)),
                  request((ChatTurn("user", "Ana Ruiz again"),), system="s"))
    assert inner.requests[0].turns[0].text == "Ana Ruiz again"
