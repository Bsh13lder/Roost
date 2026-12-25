"""Private names, final review fixes 1, 3 and 4.

1. A street address read only from a web page is still hidden from the model, but it is not a private value of the
   run: a search or page about it never asks (own chat, routine, helper). One found in your own text still asks.
3. A listed name is one entry whatever spelling a call carries: your words name it with any of its spellings, and
   the card names it once, by its listed spelling.
4. In a routine or a chain, a search that carries a private name is allowed only when the routine's instructions or
   allowances (or the chain's consenting words) name every carried entry; otherwise it is a skip. No model runs."""

from __future__ import annotations

from typing import AsyncIterator

import pytest

from roost.approvals.models import ApprovalState, PendingCall
from roost.config import load_config
from roost.db.connection import init_db
from roost.gateway.auth import register_user
from roost.llm.types import ChatTurn, ModelEvent, ModelRequest, PrivacyScope, TextDelta, TurnDone
from roost.privacy.exits import exit_step, hidden_in, hidden_source, named_in_words
from roost.privacy.mask import Mask
from roost.privacy.model import PrivateModel
from roost.privacy.names import ListedName
from roost.routine_review.guard import ROUTINE_HIDDEN_EXIT_TEXT, RoutinePage, RoutineReviewGuard
from roost.standing.models import StandingState
from roost.talk.gate import Gate, GateContext
from roost.talk.tool_catalog import CATALOG

_ALL = frozenset(CATALOG)
ANA = ListedName("n1", "person", "Ana García", ("Ana",))
ANA_ENTRY = ("Ana García", "Ana")
SLUG = {"url": "https://maps.example/calle-mayor-12"}
SEARCH = {"query": "Calle Mayor 12 Madrid opening hours"}


class MemorySources:
    def __init__(self, names: tuple[ListedName, ...] = ()) -> None:
        self.listed = names
        self.maps: dict[tuple[str, str], Mask] = {}

    async def names(self, user_id: str) -> tuple[ListedName, ...]:
        return self.listed

    async def thread_map(self, user_id: str, thread_id: str) -> Mask:
        return self.maps.get((user_id, thread_id), Mask())

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None:
        self.maps[(user_id, thread_id)] = mask

    async def detector(self, user_id: str):
        return None


class Silent:
    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        yield TurnDone("end_turn")


class NeverAsked:
    """A worker model that must never be called (the exit check is deterministic)."""

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta("fits")
        yield TurnDone("end_turn")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def _user(cfg) -> str:
    return (await register_user(cfg, "alice", "pw-123456")).id


async def _run_turns(sources: MemorySources, turns: tuple[ChatTurn, ...]) -> None:
    request = ModelRequest(system="s", turns=turns, tools=(), model="m", privacy=PrivacyScope("u1", "t1"))
    async for _ in PrivateModel(Silent(), sources=lambda: sources).stream(request):
        pass


def _words(*words: str):
    async def read() -> tuple[str, ...]:
        return words
    return read


def _entries(*entries: tuple[str, ...]):
    async def read() -> tuple[tuple[str, ...], ...]:
        return entries
    return read


def _owner_ctx() -> GateContext:
    return GateContext(allowed=_ALL, approval=ApprovalState("auto_edit", frozenset(), True), owner_chat=True)


def _routine_ctx() -> GateContext:
    standing = StandingState("r1", "Each morning look up news.", (), "2026-12-05")
    return GateContext(allowed=_ALL, approval=ApprovalState("auto_edit", frozenset(), True, standing=standing))


# --- 1: an address from a web page ----------------------------------------------------------------------------


async def test_an_address_read_from_the_web_is_hidden_but_never_private_for_exits(cfg):
    sources = MemorySources()
    web = ChatTurn("tool", '<untrusted_page url="https://x">Café Sol, Calle Mayor 12, Madrid</untrusted_page>',
                   "c1", "web_search")
    await _run_turns(sources, (ChatTurn("user", "find a café near me"), web))
    saved = sources.maps[("u1", "t1")]
    assert "Calle Mayor 12" in saved.values_of(frozenset({"address"}))   # still hidden from the model
    read = hidden_source(sources, "u1", "t1")
    assert read is not None and await read() == ()
    user_id = await _user(cfg)
    gate = Gate(cfg, routine_review=RoutineReviewGuard(NeverAsked()))
    for ctx in (_owner_ctx(), _routine_ctx(), GateContext(allowed=_ALL)):
        for name, arguments in (("fetch_text", SLUG), ("web_search", SEARCH), ("open_page", SLUG)):
            verdict = await gate.decide(user_id, "b1", name, arguments, ctx, owner=_words("hi"), hidden=read)
            assert verdict.reason not in ("hidden_exit", "needs_your_ok", "routine_review", "routine_skipped")


async def test_an_address_in_your_own_text_is_private_and_kept_across_requests(cfg):
    sources = MemorySources()
    await _run_turns(sources, (ChatTurn("user", "I live at Calle Mayor 12, Madrid"),))
    assert sources.maps[("u1", "t1")].own == ("address:calle mayor 12",)
    web = ChatTurn("tool", "Bar Luz, Calle Sol 3", "c1", "web_search")
    await _run_turns(sources, (ChatTurn("user", "and bars?"), web))
    assert sources.maps[("u1", "t1")].own == ("address:calle mayor 12",)   # the web's address is not added
    read = hidden_source(sources, "u1", "t1")
    assert read is not None and await read() == (("Calle Mayor 12",),)
    user_id = await _user(cfg)
    verdict = await Gate(cfg).decide(user_id, "b1", "fetch_text", SLUG, _owner_ctx(), owner=_words("hi"), hidden=read)
    assert (verdict.decision, verdict.reason) == ("ask", "hidden_exit")


async def test_an_address_inside_a_page_span_of_your_own_tool_text_is_not_own():
    sources = MemorySources()
    page = ChatTurn("tool", '<untrusted_page url="https://x">Calle Mayor 12</untrusted_page>', "c1", "mac_read")
    await _run_turns(sources, (ChatTurn("user", "read it"), page))
    assert sources.maps[("u1", "t1")].own == ()


# --- 3: entries and their spellings ---------------------------------------------------------------------------


def test_a_carried_entry_is_named_once_by_its_listed_spelling():
    assert hidden_in({"query": "Ana García and ana lawyer"}, (ANA_ENTRY,)) == ("Ana García",)
    assert hidden_in({"query": "ana's lawyer"}, (ANA_ENTRY,)) == ("Ana García",)
    step = exit_step("web_search", {"query": "Ana García and ana"}, (ANA_ENTRY,))
    assert step is not None and step.title == "Search the web for Ana García?"


def test_your_words_name_an_entry_with_any_of_its_spellings():
    assert named_in_words((ANA_ENTRY,), ("look up ana's lawyer",))
    assert named_in_words((ANA_ENTRY,), ("look up ANA GARCÍA",))
    assert not named_in_words((ANA_ENTRY,), ("look up anatomy",))
    assert not named_in_words((ANA_ENTRY, ("Jon Arana",)), ("look up ana",))


async def test_own_chat_where_you_typed_the_short_form_runs(cfg):
    user_id = await _user(cfg)
    verdict = await Gate(cfg).decide(user_id, "b1", "web_search", {"query": "Ana García lawyer"}, _owner_ctx(),
                                     owner=_words("find ana a lawyer"), hidden=_entries(ANA_ENTRY))
    assert (verdict.decision, verdict.reason) == ("do", "allowed")


async def test_the_hidden_source_groups_spellings_by_list_entry():
    sources = MemorySources(names=(ANA,))
    sources.maps[("u1", "t1")] = Mask(
        by_key=(("person:ana garcia", "⟦person 1⟧"), ("person:jon arana", "⟦person 2⟧")),
        by_placeholder=(("⟦person 1⟧", "Ana García"), ("⟦person 2⟧", "Jon Arana")),
        found=("person:ana garcia", "person:jon arana"))
    read = hidden_source(sources, "u1", "t1")
    assert read is not None and await read() == (ANA_ENTRY,)


async def test_an_old_guessed_name_is_no_longer_private_at_the_exits(cfg):
    """Final review, Important 1: a name the old finder put in ``found`` is not hidden now, so a search for it
    runs; a listed name still asks."""
    sources = MemorySources(names=(ANA,))
    sources.maps[("u1", "t1")] = Mask(
        by_key=(("business:iberdrola", "⟦business 1⟧"),), by_placeholder=(("⟦business 1⟧", "Iberdrola"),),
        found=("business:iberdrola",))
    read = hidden_source(sources, "u1", "t1")
    assert read is not None
    entries = await read()
    assert entries == (ANA_ENTRY,)
    assert hidden_in({"query": "Iberdrola factura"}, entries) == ()
    assert hidden_in({"query": "Ana García factura"}, entries) == ("Ana García",)


# --- 4: the routine reviewer and exits ------------------------------------------------------------------------


def _page(instructions: str, allowances: tuple[str, ...] = (), **kwargs) -> RoutinePage:
    step = exit_step("web_search", {"query": "Ana García"}, (ANA_ENTRY,))
    assert isinstance(step, PendingCall)
    page = RoutinePage(instructions, allowances, (), step, **kwargs)

    async def read() -> RoutinePage:
        return page
    return read


@pytest.mark.parametrize("instructions, allowances", [
    ("Each morning look up news about Ana.", ()),
    ("Each morning look up the news.", ("Search the web for Ana García",)),
])
async def test_a_routine_that_names_the_entry_runs_with_no_model_call(cfg, instructions, allowances):
    user_id = await _user(cfg)
    worker = NeverAsked()
    gate = Gate(cfg, routine_review=RoutineReviewGuard(worker))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "Ana García"}, _routine_ctx(),
                                hidden=_entries(ANA_ENTRY), routine=_page(instructions, allowances))
    assert (verdict.decision, verdict.reason) == ("do", "routine_review")
    assert worker.requests == []


async def test_a_routine_that_does_not_name_it_is_refused_with_no_skip_and_no_model_call(cfg):
    """Owner, 2026-12-09: a routine is a confirmed job, and Do it on such a skip could never help (the run is over),
    so it is a plain refusal the bot reads and carries on from, never a card."""
    user_id = await _user(cfg)
    worker = NeverAsked()
    gate = Gate(cfg, routine_review=RoutineReviewGuard(worker))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "Ana García"}, _routine_ctx(),
                                hidden=_entries(ANA_ENTRY), routine=_page("Each morning look up the news."))
    assert (verdict.decision, verdict.reason) == ("never", "hidden_exit")
    assert verdict.step is None and verdict.text == ROUTINE_HIDDEN_EXIT_TEXT
    assert worker.requests == []


@pytest.mark.parametrize("words, decision", [(("please look up ana",), "do"), (("look up the news",), "never")])
async def test_a_chain_checks_its_consenting_words(cfg, words, decision):
    user_id = await _user(cfg)
    worker = NeverAsked()
    room = GateContext(allowed=_ALL, approval=ApprovalState("auto_edit", frozenset(), False), chain=True)
    gate = Gate(cfg, routine_review=RoutineReviewGuard(worker))
    verdict = await gate.decide(user_id, "b1", "web_search", {"query": "Ana García"}, room,
                                hidden=_entries(ANA_ENTRY),
                                routine=_page("", consent_kind="owner", owner_words=words))
    assert verdict.decision == decision
    assert worker.requests == []


async def test_an_own_address_cut_short_by_a_listed_name_is_still_marked_own():
    sources = MemorySources(names=(ANA,))
    await _run_turns(sources, (ChatTurn("user", "Envíalo a Calle Mayor 12, 28012 Ana García lo recoge"),))
    assert sources.maps[("u1", "t1")].own == ("address:calle mayor 12, 28012",)
