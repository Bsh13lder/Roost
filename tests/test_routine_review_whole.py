"""The routine checks refuse what they can't read whole (the owner-chat check's ``fits_whole`` rule, carried to the
routine reviewers): a change whose title, record or a row, or an act whose button, a box's label or its typed text,
is longer than its cap is a "no" (a skip) with no model call, because what runs is the whole step. The caps are
large enough that an ordinary message is still reviewed."""

from __future__ import annotations

from typing import AsyncIterator

from roost.approvals.models import ArgRow
from roost.llm.types import ModelEvent, ModelRequest, TextDelta, TurnDone
from roost.routine_review.act_check import ActFacts, act_fits, act_whole
from roost.routine_review.check import ChangeFacts, change_fits, change_whole
from roost.routine_review.constants import (
    ROUTINE_ACT_DRAFT_CHARS, ROUTINE_ACT_LABEL_CHARS, ROUTINE_REVIEW_ROW_CHARS,
)

ORDINARY_MESSAGE_CHARS = 1500   # a long cover letter or reply still goes to the reviewer


class Saying:
    def __init__(self, reply: str = "fits") -> None:
        self.reply = reply
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        yield TextDelta(self.reply)
        yield TurnDone("end_turn")


CHANGE = ChangeFacts("Each morning tidy my notes.", (), (), "update_note", "Change a note",
                     (ArgRow("note", "Note", "n-1"), ArgRow("body", "Text", "short")), record="Ideas")
ACT = ActFacts("Reply to new messages on upwork.", (), (), "send", "upwork.com", "", "Send",
               (("Message", "Thanks, I'll look today."),))


def test_the_caps_leave_room_for_an_ordinary_message():
    assert ROUTINE_REVIEW_ROW_CHARS >= ORDINARY_MESSAGE_CHARS
    assert ROUTINE_ACT_DRAFT_CHARS >= ORDINARY_MESSAGE_CHARS


async def test_an_over_cap_draft_is_a_no_with_no_model_call():
    worker = Saying()
    long = ActFacts(**{**ACT.__dict__, "drafts": (("Message", "a" * (ROUTINE_ACT_DRAFT_CHARS + 1)),)})
    assert not act_whole(long)
    assert await act_fits(worker, long) is False and worker.requests == []


async def test_an_over_cap_button_or_box_label_is_a_no_with_no_model_call():
    worker = Saying()
    button = ActFacts(**{**ACT.__dict__, "button": "b" * (ROUTINE_ACT_LABEL_CHARS + 1)})
    label = ActFacts(**{**ACT.__dict__, "drafts": (("l" * (ROUTINE_ACT_LABEL_CHARS + 1), "hi"),)})
    for facts in (button, label):
        assert await act_fits(worker, facts) is False
    assert worker.requests == []


async def test_a_draft_at_the_cap_is_still_reviewed():
    worker = Saying()
    at_cap = ActFacts(**{**ACT.__dict__, "drafts": (("Message", "a" * ROUTINE_ACT_DRAFT_CHARS),)})
    assert act_whole(at_cap)
    assert await act_fits(worker, at_cap) is True and len(worker.requests) == 1


async def test_an_over_cap_record_row_is_a_no_with_no_model_call():
    worker = Saying()
    long = ChangeFacts(**{**CHANGE.__dict__, "rows": (ArgRow("body", "Text", "x" * (ROUTINE_REVIEW_ROW_CHARS + 1)),)})
    assert not change_whole(long)
    assert await change_fits(worker, long) is False and worker.requests == []


async def test_an_over_cap_title_or_record_is_a_no_with_no_model_call():
    worker = Saying()
    title = ChangeFacts(**{**CHANGE.__dict__, "title": "t" * (ROUTINE_REVIEW_ROW_CHARS + 1)})
    record = ChangeFacts(**{**CHANGE.__dict__, "record": "r" * (ROUTINE_REVIEW_ROW_CHARS + 1)})
    for facts in (title, record):
        assert await change_fits(worker, facts) is False
    assert worker.requests == []


async def test_a_row_at_the_cap_is_still_reviewed():
    worker = Saying()
    at_cap = ChangeFacts(**{**CHANGE.__dict__, "rows": (ArgRow("body", "Text", "x" * ROUTINE_REVIEW_ROW_CHARS),)})
    assert change_whole(at_cap)
    assert await change_fits(worker, at_cap) is True and len(worker.requests) == 1


async def test_the_guard_skips_an_over_cap_send_and_keeps_its_whole_step():
    from dataclasses import replace

    from roost.approvals.models import DraftBox
    from roost.routine_review.guard import ACT_SKIPPED_TEXT, RoutineReviewGuard
    from roost.talk.verdict import Verdict
    from test_routine_act_check import _act_step, _ctx, _page, _source

    worker = Saying()
    long = "a" * 5000
    step = replace(_act_step(), drafts=(DraftBox("Message", long),))
    no = await RoutineReviewGuard(worker).confirm(Verdict("do", "routine_review"), "click", _ctx(),
                                                  _source(_page(step)))
    assert (no.decision, no.reason, no.text) == ("never", "routine_skipped", ACT_SKIPPED_TEXT)
    assert no.step is not None and no.step.drafts[0].text == long and worker.requests == []
