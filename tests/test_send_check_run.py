"""The Send check on the fake screen (owner, 2026-12-21): in your own chat, Gigs types its own cover letter and
clicks Send. The check on the bot's own model reads your chat and the box; "fits" sends, anything else is the Send
card saying why. No real model: a fake worker answers."""

from __future__ import annotations

from dataclasses import replace

import pytest

from roost.approvals.texts import UNSURE_SEND_TEXT
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.talk.gate import Gate

from cu_run_helpers import ctx, make_cu_rig, step
from test_cu_send_card import _COVER, _SEND_14, _URL, UPWORK
from test_send_check import Saying
from roost.send_check.guard import SendCheckGuard

_ASK = "Write Dana a short reply on upwork in the cover letter and send it"
_LETTER = "Hi Dana, I built a platform with consent and audit logs for small shops."


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


async def _send(cfg, worker: Saying):
    rig = await make_cu_rig(cfg, _ASK, screen=UPWORK)
    rig = replace(rig, gate=Gate(cfg, send_check=SendCheckGuard(worker)))
    cu = rig.computer()
    own = replace(ctx(mode="auto_edit"), owner_chat=True)
    await step(cu, "look", own)
    await step(cu, "click", own, target={"text": "Cover letter"}, expect="the box is focused")
    await step(cu, "type", own, text=_LETTER, expect="the text is in the box")
    sent = await step(cu, "click", own, target={"text": "Send for 14 Connects"}, expect="the proposal is sent")
    return rig, sent


async def test_a_send_the_check_doubts_parks_on_the_send_card_saying_why(cfg):
    worker = Saying("ask")
    rig, sent = await _send(cfg, worker)
    assert sent.parked is not None and sent.parked.detail == UNSURE_SEND_TEXT
    assert rig.page.state_name == "form"
    text = worker.requests[0].turns[0].text
    assert "Write Dana a short reply" in text and "consent and audit logs" in text and _COVER.text in text


async def test_a_send_the_check_finds_asked_for_goes_out(cfg):
    rig, sent = await _send(cfg, Saying("fits"))
    assert sent.parked is None, sent.text
    assert rig.page.state_name == "sent"


# ---- a file sent with an empty box (owner, 2026-12-24: the PDF for a WhatsApp chat) -------------------------------

_BID = fake_target("field", "Bid", 300, 430, width=400, tag="input")
_NEXT = fake_target("button", "Submit form", 300, 640, width=220, tag="button")
_CHAT = FakeScreenState(url=_URL, title="Chat", targets=(_COVER, _BID, _SEND_14, _NEXT), text="Chat",
                        on_click={"Send for 14 Connects": "again", "Submit form": "again"})
CHAT = script([("chat", _CHAT), ("again", replace(_CHAT, on_click={"Send for 14 Connects": "sent"})),
               ("sent", replace(_CHAT, targets=()))])


async def _chat(cfg, monkeypatch, answer: str, *typed: tuple[str, str]):
    """A run that typed into ``typed``; what each box reads now is ``held[node]``, to change afterwards."""
    worker, held = Saying(answer), {}
    rig = await make_cu_rig(cfg, _ASK, screen=CHAT)
    rig = replace(rig, gate=Gate(cfg, send_check=SendCheckGuard(worker)))
    cu, own = rig.computer(), replace(ctx(mode="auto_edit"), owner_chat=True)
    await step(cu, "look", own)
    for label, text in typed:
        await step(cu, "click", own, target={"text": label}, expect="the box is focused")
        await step(cu, "type", own, text=text, expect="the text is in the box")
        held[(_COVER if label == _COVER.text else _BID).node_id] = text

    async def now(node: int):
        return held.get(node)
    monkeypatch.setattr(rig.desk._screen_page, "box_text", now)

    async def send(button: str = "Send for 14 Connects"):
        return await step(cu, "click", own, target={"text": button}, expect="it is sent")
    return worker, held, send


@pytest.mark.parametrize("after", ["", None])
async def test_a_box_whose_text_was_checked_and_sent_asks_nothing_when_the_file_goes(cfg, monkeypatch, after):
    worker, held, send = await _chat(cfg, monkeypatch, "fits", ("Cover letter", _LETTER))
    assert (await send()).parked is None and len(worker.requests) == 1
    held[_COVER.node_id] = after                       # the message went out; the next send is the file
    second = await send()
    assert second.parked is None and len(worker.requests) == 1, second.text


@pytest.mark.parametrize("now", ["", None])
async def test_a_box_never_sent_that_shows_no_text_still_asks(cfg, monkeypatch, now):
    """The page took the text somewhere Roost can't see (an editor that empties its box, a redrawn box)."""
    _, held, send = await _chat(cfg, monkeypatch, "ask", ("Cover letter", _LETTER))
    held[_COVER.node_id] = now
    sent = await send()
    assert sent.parked is not None and sent.parked.drafts_cut


async def test_a_lost_box_asks_even_when_another_box_holds_your_own_words(cfg, monkeypatch):
    _, held, send = await _chat(cfg, monkeypatch, "fits", ("Cover letter", _LETTER), ("Bid", _ASK))
    held[_COVER.node_id] = None                        # the page drew the letter's box again
    sent = await send()
    assert sent.parked is not None and sent.parked.drafts_cut


async def test_text_typed_after_a_send_is_checked_again(cfg, monkeypatch):
    worker, held, send = await _chat(cfg, monkeypatch, "fits", ("Cover letter", _LETTER))
    await send()
    await send()                                       # the box still holds it: a second send is judged again
    assert len(worker.requests) == 2


async def test_a_letter_a_form_step_took_still_meets_the_check_at_the_final_send(cfg, monkeypatch):
    """A proposal in two pages: the letter's box is gone by the second, and no Send judged it yet."""
    worker, held, send = await _chat(cfg, monkeypatch, "ask", ("Cover letter", _LETTER))
    assert (await send("Submit form")).parked is None
    held.clear()
    sent = await send()
    assert sent.parked is not None and not sent.parked.drafts_cut
