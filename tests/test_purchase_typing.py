"""Buy on your word, task 6: a plain number typed into a box whose own label names a price, bid, amount or
quantity is never a phone number or a secret, so typing it never asks. Every other box keeps the contact and
secret rules, and so does text that is more than a number."""

from __future__ import annotations

import pytest

from roost.computer_use.models import TypeIn
from roost.computer_use.resolve import resolve_type
from roost.computer_use.text_source import ApprovedTexts, text_flags
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.purchases.rules import amount_flags

from cu_run_helpers import make_cu_rig, step

_PHONE_LIKE = "612345678"                       # nine digits: read as a phone number anywhere else
_CARD_LIKE = "4111111111111111"                 # sixteen digits: read as a card number (a secret) anywhere else
_TRIES = 7                                      # joined, far longer than one number may be
_BOTH = frozenset({"contact", "secret"})
_NO_TEXTS = ApprovedTexts(messages=(), cards={}, notes={})

_BID = fake_target("field", "Bid", 100, 100, width=300, tag="input", input_type="text")
_MESSAGE = fake_target("field", "Message", 100, 200, width=400, tag="textarea")
_UNLABELLED = fake_target("field", "", 100, 300, width=300, tag="input", input_type="text")
_FORM = script([
    ("form", FakeScreenState(url="https://shop.example/job", title="Job", targets=(_BID, _MESSAGE, _UNLABELLED))),
])


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


class _FocusedPage:
    """The least of a page ``resolve_type`` reads: the focused box and a picture to crop."""

    def __init__(self, target, shot: bytes) -> None:
        self._target, self._shot = target, shot

    async def focused(self):
        return self._target

    async def targets(self):
        return (self._target,)

    async def screenshot(self) -> bytes:
        return self._shot


async def _resolved_flags(rig, target, text: str) -> frozenset[str]:
    page = _FocusedPage(target, await rig.desk._screen_page.screenshot())
    r = await resolve_type(page, TypeIn(text=text, expect="typed"), "https://shop.example/job", _NO_TEXTS)
    return r.text_flags


# -- the one rule (pure) ------------------------------------------------------------------------------------------

def test_the_numbers_used_here_are_flagged_elsewhere():
    assert text_flags(_PHONE_LIKE) == frozenset({"contact"})
    assert "secret" in text_flags(_CARD_LIKE)


def test_a_number_in_an_amount_box_drops_contact_and_secret():
    assert amount_flags(_BID, _PHONE_LIKE, _BOTH) == frozenset()
    assert amount_flags(_BID, "$550", frozenset({"contact"})) == frozenset()


def test_other_boxes_and_other_text_keep_their_flags():
    assert amount_flags(_MESSAGE, _PHONE_LIKE, _BOTH) == _BOTH
    assert amount_flags(_UNLABELLED, _PHONE_LIKE, _BOTH) == _BOTH
    assert amount_flags(None, _PHONE_LIKE, _BOTH) == _BOTH
    assert amount_flags(_BID, "call 612345678", _BOTH) == _BOTH               # more than a number
    assert amount_flags(_BID, "ana@example.com", frozenset({"contact"})) == frozenset({"contact"})


def test_earlier_typing_in_the_box_counts():
    assert amount_flags(_BID, "550", _BOTH, prior="550" * 9) == frozenset()         # the same bid, tried again
    assert amount_flags(_BID, "678", _BOTH, prior="call 612 345") == _BOTH          # words were typed there
    assert amount_flags(_MESSAGE, "678", _BOTH, prior="612 345") == _BOTH


def test_no_flags_stay_no_flags():
    assert amount_flags(_BID, "550", frozenset()) == frozenset()
    assert amount_flags(_MESSAGE, "hello", frozenset()) == frozenset()


# -- resolve_type -------------------------------------------------------------------------------------------------

async def test_bid_550_in_bid_box_has_no_flags(cfg):
    rig = await make_cu_rig(cfg, "Bid on it")
    for text in ("550", "550550550", _PHONE_LIKE, _CARD_LIKE):
        assert await _resolved_flags(rig, _BID, text) == frozenset()


async def test_phone_in_message_box_still_flagged(cfg):
    rig = await make_cu_rig(cfg, "Bid on it")
    assert await _resolved_flags(rig, _MESSAGE, _PHONE_LIKE) == frozenset({"contact"})
    assert await _resolved_flags(rig, _BID, "call 612345678") == frozenset({"contact"})


async def test_number_in_unlabelled_box_still_flagged(cfg):
    rig = await make_cu_rig(cfg, "Bid on it")
    assert await _resolved_flags(rig, _UNLABELLED, _PHONE_LIKE) == frozenset({"contact"})
    assert "secret" in await _resolved_flags(rig, _UNLABELLED, _CARD_LIKE)


# -- the run: typing it never asks --------------------------------------------------------------------------------

async def _focused_run(cfg, label: str, monkeypatch=None):
    rig = await make_cu_rig(cfg, "Bid on it and tell them to call my office")    # no number is yours
    rig.desk.serve_screen(_FORM)
    if monkeypatch is not None:
        async def unreadable(_node: int) -> None:      # a box Roost can't read back, so typing may only add to it
            return None
        monkeypatch.setattr(rig.desk._screen_page, "box_text", unreadable)
    cu = rig.computer()
    await step(cu, "look")
    await step(cu, "click", target={"text": label}, expect="focused")
    return rig, cu


async def test_a_phone_like_bid_runs_with_no_card(cfg):
    rig, cu = await _focused_run(cfg, "Bid")
    typed = await step(cu, "type", text=_PHONE_LIKE, source={"from": "message"}, expect="typed")
    assert typed.parked is None and rig.desk._screen_page.pasted_lengths == (len(_PHONE_LIKE),)


async def test_the_same_number_in_the_message_box_still_asks(cfg):
    rig, cu = await _focused_run(cfg, "Message")
    typed = await step(cu, "type", text=_PHONE_LIKE, source={"from": "message"}, expect="typed")
    assert typed.parked is not None and typed.parked.floor == "contact"
    assert rig.desk._screen_page.pasted_lengths == ()


async def test_a_bid_typed_again_into_a_box_roost_cannot_read_never_asks(cfg, monkeypatch):
    rig, cu = await _focused_run(cfg, "Bid", monkeypatch)
    for _ in range(_TRIES):                             # joined, "550550550550" reads as a phone number
        typed = await step(cu, "type", text="550", source={"from": "message"}, expect="typed")
        assert typed.parked is None
        await step(cu, "look")
    assert rig.desk._screen_page.pasted_lengths == (3,) * _TRIES


async def test_words_then_a_number_in_an_unreadable_bid_box_still_ask(cfg, monkeypatch):
    rig, cu = await _focused_run(cfg, "Bid", monkeypatch)
    first = await step(cu, "type", text="call 612 345", source={"from": "message"}, expect="typed")
    assert first.parked is None
    await step(cu, "look")
    second = await step(cu, "type", text="678", source={"from": "message"}, expect="typed")
    assert second.parked is not None and second.parked.floor == "contact"     # the box holds more than a number
