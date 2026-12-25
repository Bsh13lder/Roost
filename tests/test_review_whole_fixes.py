"""Review fixes for the whole-read rule (smart reviewer 2, Task 8 follow-ups).

- A run that typed into more boxes than a Send card holds (``CU_DRAFT_BOXES_MAX``), or a box whose read-back hit
  ``CU_BOX_TEXT_MAX_CHARS``, marks the step ``drafts_cut``: the Send card says so in a row, and the routine act check
  refuses it with no model call (the click would submit what nobody saw).
- The act check reads the button in the card's order (visible words first).
- A chain's consent is empty when one of your messages is longer than ``CHAIN_CONSENT_CHARS`` (never cut), and the
  routine checks refuse a consent field (owner words, instructions, an allowance, an answer) past its cap.
- An at-cap value reaches the check input whole; an over-cap host or nav host is a no."""

from __future__ import annotations

from dataclasses import replace
from typing import AsyncIterator

import pytest

from roost.approvals.models import ArgRow, DraftBox, PendingCall, step_from_dict, step_to_dict
from roost.approvals.rows import DRAFTS_CUT_LABEL, DRAFTS_CUT_TEXT
from roost.config import load_config
from roost.constants import CU_BOX_TEXT_MAX_CHARS, CU_DRAFT_BOXES_MAX
from roost.db.connection import init_db
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, TurnDone
from roost.routine_review.act_check import ActFacts, act_fits, act_whole, check_input as act_input
from roost.routine_review.check import ChangeFacts, change_fits, change_whole, check_input as change_input
from roost.routine_review.constants import (
    CHAIN_CONSENT_CHARS, ROUTINE_ACT_DRAFT_CHARS, ROUTINE_ACT_LABEL_CHARS, ROUTINE_REVIEW_INSTRUCTIONS_CHARS,
    ROUTINE_REVIEW_ROW_CHARS,
)
from roost.routine_review.guard import RoutinePage, act_facts

from cu_run_helpers import make_cu_rig, step
from test_routine_act_check import _act_step


class Saying:
    def __init__(self, reply: str = "fits") -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


ACT = ActFacts("Reply to new messages on upwork.", (), (), "send", "upwork.com", "", "Send",
               (("Message", "Thanks, I'll look today."),))
CHANGE = ChangeFacts("Each morning tidy my notes.", (), (), "update_note", "Change a note",
                     (ArgRow("body", "Text", "hi"),))


# --- 1. more boxes than a card holds ----------------------------------------------------------------------------

_BOXES = tuple(fake_target("field", f"Answer {n}", 300, 100 + 40 * n, width=400, tag="input")
               for n in range(CU_DRAFT_BOXES_MAX + 1))
_SEND = fake_target("button", "Send", 300, 100 + 40 * (CU_DRAFT_BOXES_MAX + 2), tag="button")
_FORM = script([
    ("form", FakeScreenState(url="https://www.upwork.com/apply/", title="Apply", targets=(*_BOXES, _SEND),
                             text="Apply", on_click={"Send": "sent"})),
    ("sent", FakeScreenState(url="https://www.upwork.com/done/", title="Done", text="Sent")),
])


async def test_nine_typed_boxes_mark_the_send_card_cut_and_say_so(cfg):
    rig = await make_cu_rig(cfg, "Fill in the upwork form and send it", screen=_FORM)
    cu = rig.computer()
    await step(cu, "look")
    for n in range(CU_DRAFT_BOXES_MAX + 1):
        await step(cu, "click", target={"text": f"Answer {n}"}, expect="focused")
        await step(cu, "type", text=f"answer number {n}", expect="typed")
    asked = await step(cu, "click", target={"text": "Send"}, expect="sent")
    card = asked.parked
    assert card is not None and rig.page.state_name == "form"
    assert len(card.drafts) == CU_DRAFT_BOXES_MAX and card.drafts_cut is True
    assert "Answer 0" not in [box.label for box in card.drafts]
    rows = {row.label: row.value for row in card.rows}
    assert rows[DRAFTS_CUT_LABEL] == DRAFTS_CUT_TEXT
    assert step_from_dict(step_to_dict(card)).drafts_cut is True


async def test_eight_typed_boxes_are_whole(cfg):
    rig = await make_cu_rig(cfg, "Fill in the upwork form and send it", screen=_FORM)
    cu = rig.computer()
    await step(cu, "look")
    for n in range(CU_DRAFT_BOXES_MAX):
        await step(cu, "click", target={"text": f"Answer {n}"}, expect="focused")
        await step(cu, "type", text=f"answer number {n}", expect="typed")
    card = (await step(cu, "click", target={"text": "Send"}, expect="sent")).parked
    assert card is not None and card.drafts_cut is False
    assert DRAFTS_CUT_LABEL not in {row.label for row in card.rows}
    assert "drafts_cut" not in step_to_dict(card)        # older stored cards keep their exact shape


async def test_a_cut_step_is_refused_by_the_act_check_with_no_model_call():
    worker = Saying()
    page = RoutinePage("Reply to messages on upwork.", (), (), replace(_act_step(), drafts_cut=True))
    facts = act_facts(page)
    assert facts is not None and facts.drafts_cut and not act_whole(facts)
    assert await act_fits(worker, facts) is False and worker.requests == []


def test_a_read_back_at_the_box_cap_cannot_be_whole():
    assert CU_BOX_TEXT_MAX_CHARS > ROUTINE_ACT_DRAFT_CHARS


# --- 3. the button as the card reads it -------------------------------------------------------------------------


def test_the_button_is_read_in_the_cards_order():
    step = _act_step("Send")
    from roost.computer_use.models import resolution_from_json, resolution_to_json
    r = resolution_from_json(step.act)
    shown = replace(r, target=replace(r.target, text="aria Send", visible_text="Send for 12 Connects"))
    facts = act_facts(RoutinePage("Reply.", (), (), replace(step, act=resolution_to_json(shown))))
    assert facts is not None and facts.button == "Send for 12 Connects"


# --- 4. consent is never cut ------------------------------------------------------------------------------------


async def test_an_over_cap_owner_word_or_instruction_is_a_no_with_no_model_call():
    worker = Saying()
    long_word = "w" * (CHAIN_CONSENT_CHARS + 1)
    cases = (
        replace(CHANGE, consent_kind="owner", owner_words=("tidy my notes", long_word)),
        replace(CHANGE, instructions="i" * (ROUTINE_REVIEW_INSTRUCTIONS_CHARS + 1)),
        replace(CHANGE, allowances=("a" * (ROUTINE_REVIEW_ROW_CHARS + 1),)),
        replace(CHANGE, answers=("q" * (ROUTINE_REVIEW_ROW_CHARS + 1),)),
    )
    for facts in cases:
        assert not change_whole(facts)
        assert await change_fits(worker, facts) is False
    long_instructions = replace(ACT, instructions="i" * (ROUTINE_REVIEW_INSTRUCTIONS_CHARS + 1))
    assert await act_fits(worker, long_instructions) is False
    assert worker.requests == []


def test_owner_words_at_the_cap_reach_the_check_whole():
    word = "w" * CHAIN_CONSENT_CHARS
    facts = replace(CHANGE, consent_kind="owner", owner_words=(word,))
    assert change_whole(facts) and word in change_input(facts)


# --- 5. at-cap values whole, over-cap hosts -----------------------------------------------------------------------


def test_at_cap_values_reach_the_check_input_whole():
    row = "x" * ROUTINE_REVIEW_ROW_CHARS
    assert f">{row}</row>" in change_input(replace(CHANGE, rows=(ArgRow("body", "Text", row),)))
    draft = "d" * ROUTINE_ACT_DRAFT_CHARS
    button = "b" * ROUTINE_ACT_LABEL_CHARS
    text = act_input(replace(ACT, button=button, drafts=(("Message", draft),)))
    assert f">{draft}</typed>" in text and f">{button}</button>" in text


async def test_an_over_cap_host_or_nav_host_is_a_no_with_no_model_call():
    worker = Saying()
    for facts in (replace(ACT, host="h" * (ROUTINE_ACT_LABEL_CHARS + 1)),
                  replace(ACT, nav_host="n" * (ROUTINE_ACT_LABEL_CHARS + 1))):
        assert not act_whole(facts)
        assert await act_fits(worker, facts) is False
    assert worker.requests == []


def test_a_pending_call_with_no_cut_reads_back_whole():
    plain = PendingCall(tool="click", arguments={}, topic=None, title="Send", drafts=(DraftBox("Message", "hi"),))
    assert step_from_dict(step_to_dict(plain)).drafts_cut is False


async def test_a_chain_whose_owner_message_is_over_the_cap_has_no_consent(cfg):
    from roost.work.models import WorkKind
    from team_helpers import make_bot
    from test_chain_consent import Rig as ConsentRig, _chat, _user

    rig, user_id = ConsentRig(cfg), await _user(cfg)
    chief, helper = await make_bot(cfg, user_id, "Chief"), await make_bot(cfg, user_id, "Helper")
    chat = await _chat(rig, user_id, chief.id, "tidy my notes", "x" * (CHAIN_CONSENT_CHARS + 1))
    asked = await rig.item(user_id, chief.id, chat.id, WorkKind.MESSAGE, message_id=await rig.said(user_id, chat.id))
    root = await rig.chains.root(user_id, (await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, asked),))
    assert root is not None and await rig.chains.consent(user_id, root) is None
    at_cap = await _chat(rig, user_id, chief.id, "y" * CHAIN_CONSENT_CHARS)
    asked = await rig.item(user_id, chief.id, at_cap.id, WorkKind.MESSAGE,
                           message_id=await rig.said(user_id, at_cap.id))
    root = await rig.chains.root(user_id, (await rig.item(user_id, helper.id, None, WorkKind.HANDOFF, asked),))
    consent = await rig.chains.consent(user_id, root)
    assert consent is not None and consent.owner_words == ("y" * CHAIN_CONSENT_CHARS,)
