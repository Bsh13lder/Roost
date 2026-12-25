"""Owner, 2026-12-24: a routine's click on a button Roost can't read ("+ Add milestone", an unfamiliar tab) goes to the
routine reviewer instead of a card nobody answers: every card that expired from 2026-12-21 on was such a button. The
reviewer's question is stricter than for a send, a no is a kept skip, and Always is never offered on one. A price on
the button, a call, no name, a dialog about paying, deleting or an account, and any key keep the card."""

from __future__ import annotations

from dataclasses import replace

import pytest

from roost.computer_use.commit_words import commit_class
from roost.computer_use.models import ActResolution, resolution_to_json
from roost.desk.fake_cu import fake_target, script
from roost.desk.fake_chats import FAKE_CHATS_SEND
from roost.config import load_config
from roost.db.connection import init_db
from roost.routine_review.act_check import ROUTINE_ACT_SYSTEM, ROUTINE_PRESS_SYSTEM, act_fits, check_input
from roost.routine_review.act_rules import PRESS, act_kind, may_routine_act
from roost.routine_review.constants import ROUTINE_REVIEWER_ENV
from roost.routine_review.guard import act_facts
from roost.routine_review.models import may_allow, skip_out

from test_routine_act_check import Saying, _act_step, _page
from test_routine_act_rules import _click, _ctx, _judge
from test_routine_act_runs import REPLY, _acts, _click as _click_step, _rig, _tool
from test_routine_act_skip_do import _service


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


# --- which buttons ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("words", ["+ Add milestone", "Frobnicate", "Communities"])
def test_a_button_roost_cant_read_is_reviewed_in_a_routine(words):
    r = _click(words)
    assert commit_class(r.target) == "unknown" and act_kind(r) == PRESS
    assert _judge(r) == ("do", "routine_review")


@pytest.mark.parametrize("words, over", [
    ("Unlock for $12", {}), ("", {}), ("Yes", {"in_dialog": "Delete 3 chats?"}),
    ("Yes", {"in_dialog": "Close your account"}), ("Go", {"in_dialog": "Buy Connects"}),
    ("Voice call", {"visible_text": "ic-call"}), ("Join", {"visible_text": "ic-call"}), ("Videollamada", {}),
    ("Yes", {"in_dialog": "Call Ana?"}),
    ("Go", {"form_has_card": True}), ("Go", {"money": "card"}), ("Go", {"cross_origin_frame": True}),
])
def test_a_price_no_name_or_a_dangerous_dialog_keeps_the_card(words, over):
    r = _click(words, **over)
    assert commit_class(r.target) not in ("browsing", "consent")
    assert not may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) == ("ask", "hard_floor")


def test_a_key_on_an_unreadable_control_keeps_the_card():
    r = _click("Frobnicate")
    key = ActResolution(tool="press_key", url=r.url, host=r.host, target=r.target, point=r.point, covered_by="",
                        nav_host="", commit="unknown")
    assert act_kind(key) is None and _judge(key) == ("ask", "hard_floor")


def test_the_same_switches_keep_the_card(monkeypatch):
    r = _click("Frobnicate")
    assert _judge(r, _ctx(mode="ask")) == ("ask", "hard_floor")
    assert _judge(r, _ctx(topics=frozenset({"browsing"}))) == ("ask", "hard_floor")
    assert _judge(r, _ctx(routine=False, cards=False)) == ("never", "needs_your_ok")
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "off")
    assert _judge(r) == ("ask", "hard_floor")


# --- the question -----------------------------------------------------------------------------------------------


def _press_facts(words: str = "+ Add milestone", **over):
    r = _click(words, **over)
    return act_facts(_page(replace(_act_step(), act=resolution_to_json(r))))


async def test_an_unreadable_button_gets_the_stricter_question():
    model = Saying("fits")
    assert await act_fits(model, _press_facts()) is True
    assert model.requests[0].system == ROUTINE_PRESS_SYSTEM != ROUTINE_ACT_SYSTEM
    for never in ("pay", "send", "submit", "accept", "delete", "account"):
        assert never in ROUTINE_PRESS_SYSTEM
    for reply in ("ask", "safe", "fits, but", ""):
        assert await act_fits(Saying(reply), _press_facts()) is False


def test_the_reviewer_sees_both_names_the_dialog_and_that_a_form_is_sent():
    facts = _press_facts("Frobnicate", visible_text="ic-star", in_dialog="Pick one", is_form_submit=True)
    text = check_input(facts)
    assert "Frobnicate · ic-star" in text and "<in_dialog>Pick one</in_dialog>" in text
    assert "<sends_form>yes</sends_form>" in text


def test_a_sends_question_is_unchanged():
    text = check_input(act_facts(_page(_act_step("Send"))))
    assert "in_dialog" not in text and "sends_form" not in text


# --- a whole run ------------------------------------------------------------------------------------------------

_ADD = fake_target("button", "Add milestone", 1100, 600, width=120, tag="button")
_SCREEN = script([
    ("chat", replace(FAKE_CHATS_SEND["chat"], targets=(*FAKE_CHATS_SEND["chat"].targets, _ADD),
                     on_click={"Add milestone": "sent"})),
    ("sent", FAKE_CHATS_SEND["sent"]),
])
_STEPS = [_tool("look"), _click_step("Add milestone", "button"), [{"text": REPLY}]]


class _Answering:
    """The scripted worker with a fixed answer to the act check."""

    def __init__(self, reply: str) -> None:
        self._saying = Saying(reply)

    async def __call__(self, worker, facts, **kwargs) -> bool:
        return await act_fits(self._saying, facts, **kwargs)


async def test_a_fitting_press_clicks_with_no_card(cfg, monkeypatch):
    monkeypatch.setattr("roost.routine_review.guard.act_fits", _Answering("fits"))
    rig = await _rig(cfg, _STEPS, screen=_SCREEN)
    await rig.fire("Add a milestone on whatsapp.test.")
    assert _acts(cfg)[-1] == ("click", "do", "routine_review") and rig.page.state_name == "sent"
    assert await rig.cards.list_open(rig.user_id) == () and await rig.store.open_skips(rig.user_id) == ()


async def test_an_unsure_press_is_a_skip_you_can_do_but_never_always(cfg, monkeypatch):
    monkeypatch.setattr("roost.routine_review.guard.act_fits", _Answering("ask"))
    rig = await _rig(cfg, _STEPS, screen=_SCREEN)
    await rig.fire("Read the chat on whatsapp.test.")
    assert _acts(cfg)[-1] == ("click", "never", "routine_skipped") and rig.page.state_name == "chat"
    assert await rig.cards.list_open(rig.user_id) == ()                  # nothing waits: the run went on
    [skip] = await rig.store.open_skips(rig.user_id)
    assert may_allow(skip) is False
    assert (skip_out(skip).can_do, skip_out(skip).may_allow) == (True, False)
    service, _ = _service(rig)
    done = await service.do(rig.user_id, skip.id)
    assert done is not None and done.skip.state == "done" and rig.page.state_name == "sent"
