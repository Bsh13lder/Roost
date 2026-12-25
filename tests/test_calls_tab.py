"""Gela, 2026-12-22: WhatsApp's Calls tab (named "Calls", drawn with the icon "ic-call") parked the watcher on a card
titled "Click 'ic-call'" that expired three times. Opening the list of calls is browsing, starting a call still asks,
and a card shows the button's real name instead of its icon's code."""

from __future__ import annotations

import pytest

from roost.approvals.models import PendingCall
from roost.approvals.rows import with_rows
from roost.computer_use.commit_words import commit_class, shown_words
from roost.computer_use.lines import act_line, card_title
from roost.computer_use.models import ActResolution, PageTarget, resolution_to_json
from roost.routine_review.guard import RoutinePage, act_facts

from test_commit_words import _t


def _click(target: PageTarget) -> ActResolution:
    return ActResolution(tool="click", url="https://web.whatsapp.com/", host="web.whatsapp.com", target=target,
                         point=(32, 74), covered_by="", nav_host="", commit=commit_class(target))


def _step(target: PageTarget) -> PendingCall:
    r = _click(target)
    step = PendingCall(tool="click", arguments={"target": {"text": "Calls"}, "expect": "the calls list"},
                       topic=None, title=card_title("click", r, {}), tainted_basis=True,
                       floor="commit_click", act=resolution_to_json(r))
    shown = with_rows(step)
    assert shown is not None
    return shown


# --- opening the list of calls ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name, icon", [
    ("Calls", "ic-call"), ("Llamadas", "ic-call"), ("Calls", ""), ("Calls 2", "ic-call-filled"), ("Calls", "Calls"),
])
def test_opening_the_calls_list_is_browsing(name: str, icon: str) -> None:
    assert commit_class(_t(name, visible_text=icon)) == "browsing"


@pytest.mark.parametrize("name, icon", [
    ("Call", "ic-call"), ("Voice call", "ic-call"), ("Video call", "ic-videocam"), ("Llamar", "ic-call"),
    ("Videollamada", ""), ("Start calls", "ic-call"), ("", "ic-call"), ("ic-call", ""),
])
def test_a_button_that_starts_a_call_still_asks(name: str, icon: str) -> None:
    assert commit_class(_t(name, visible_text=icon)) == "unknown"


def test_other_words_beside_the_calls_name_still_decide() -> None:
    assert commit_class(_t("Calls", visible_text="Call")) == "unknown"
    assert commit_class(_t("Calls", visible_text="ic-videocam")) == "unknown"
    assert commit_class(_t("Calls", visible_text="ic-delete")) == "delete"
    assert commit_class(_t("Delete calls", visible_text="ic-call")) == "delete"


def test_calls_in_a_dialog_or_a_form_submit_is_not_a_tab() -> None:
    assert commit_class(_t("Calls", visible_text="ic-call", in_dialog="Call Ana?")) == "unknown"
    assert commit_class(_t("Calls", form_method="post", is_form_submit=True)) == "submit"
    assert commit_class(_t("Calls", form_method="get", is_form_submit=True)) == "unknown"


# --- the button's real name -------------------------------------------------------------------------------------


@pytest.mark.parametrize("name, visible, shown", [
    ("Voice call", "ic-call", "Voice call"), ("New chat", "new-chat-icon", "New chat"),
    ("Delete", "ic_delete", "Delete"),
    ("Voice call", "", "Voice call"), ("", "ic-call", "ic-call"),
    ("aria Send", "Send for 12 Connects", "Send for 12 Connects"),   # real words on the button still lead
    ("Get", "Icon pack", "Icon pack"),                               # words, not a code
    ("Next page", "ic-pay", "ic-pay"),                               # a code that says more than the name stays
])
def test_an_icon_code_gives_way_to_the_buttons_name(name: str, visible: str, shown: str) -> None:
    assert shown_words(_t(name, visible_text=visible)) == shown


def test_the_card_and_the_chat_line_show_the_real_name() -> None:
    target = _t("Voice call", visible_text="ic-call")
    step = _step(target)
    assert step.title == "Click 'Voice call'"
    assert {row.label: row.value for row in step.rows}["Button text"] == "Voice call"
    assert act_line("click", _click(target), {}) == "Clicked 'Voice call'"


def test_the_routine_check_reads_the_name_the_card_shows() -> None:
    step = _step(_t("Send", visible_text="ic-send-filled"))
    facts = act_facts(RoutinePage("Reply to Ana.", (), (), step))
    assert facts is not None and facts.button == "Send"
