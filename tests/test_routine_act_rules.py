"""Step 3 (R3.1): in a routine's own run, a send, post, submit or accept click or key on a plain control goes to the
routine reviewer (``routine_review``) instead of the parked Ask card. Paying, deleting, account changes,
password and file boxes, consent boxes, covered controls, new sites, contact details and secrets stay
exactly as today. Golden tables, pure: no model, no database."""

from __future__ import annotations

from dataclasses import replace

import pytest

from roost.approvals.models import ApprovalState
from roost.computer_use.commit_words import commit_class
from roost.computer_use.fence import SiteFence
from roost.computer_use.gate_rules import floor_of, judge_act
from roost.computer_use.models import ActResolution, Box, PageTarget
from roost.routine_review.act_rules import REVIEWED_ACTIONS, act_kind, may_routine_act
from roost.routine_review.constants import ROUTINE_REVIEWER_ENV
from roost.standing.models import LivePermission, StandingState
from roost.talk.verdict import GateContext

_FENCE = SiteFence(frozenset({"upwork.com"}))
_ACTS = frozenset({"click", "type", "press_key"})


def _target(text: str, **over: object) -> PageTarget:
    fields: dict[str, object] = dict(
        node_id=7, kind="button", text=text, tag="button", input_type="", box=Box(100, 200, 80, 30), form_method="",
        form_submit_text="", is_form_submit=False, link_host="", in_dialog="", in_consent=False,
        cross_origin_frame=False, editable=False, secret_field=False, searchish=False, expands=False)
    fields.update(over)
    return PageTarget(**fields)  # type: ignore[arg-type]


def _click(text: str = "Send", **over: object) -> ActResolution:
    target = _target(text, **over)
    return ActResolution(tool="click", url="https://upwork.com/messages", host="upwork.com", target=target,
                         point=(140, 215), covered_by="", nav_host="", commit=commit_class(target))


def _standing(*permissions: LivePermission) -> StandingState:
    return StandingState(routine_id="r1", instructions="Reply to new Upwork messages.", permissions=permissions,
                         today="2026-11-25")


def _ctx(*, mode: str = "auto_edit", topics: frozenset = frozenset(), routine: bool = True,
         cards: bool = True, permissions: tuple[LivePermission, ...] = ()) -> GateContext:
    state = ApprovalState(mode=mode, ask_topics=topics, cards=cards,  # type: ignore[arg-type]
                          standing=_standing(*permissions) if routine else None)
    return GateContext(allowed=_ACTS, tainted=True, approval=state, fence=_FENCE)


def _judge(r: ActResolution, ctx: GateContext | None = None) -> tuple[str, str]:
    verdict = judge_act(r.tool, r, ctx or _ctx(), _FENCE)
    return verdict.decision, verdict.reason


# --- reviewed ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("words", "kind"), [("Send", "send"), ("Post", "post"), ("Publish", "post"),
                                             ("Submit", "submit"), ("Accept", "accept"), ("Accept offer", "accept")])
def test_send_post_submit_accept_on_a_plain_control_are_reviewed(words, kind):
    r = _click(words)
    assert act_kind(r) == kind and kind in REVIEWED_ACTIONS
    assert may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) == ("do", "routine_review")


def test_an_enter_that_sends_is_reviewed_too():
    box = _target("Message", kind="field", tag="textarea", editable=True, form_submit_text="Send")
    r = ActResolution(tool="press_key", url="https://upwork.com/m", host="upwork.com", target=box, point=(1, 1),
                      covered_by="", nav_host="", commit="send")
    assert act_kind(r) == "send"
    assert _judge(r) == ("do", "routine_review")


# --- never reviewed ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("words", "over"), [
    ("Pay now", {}), ("Buy", {}), ("Submit", {"form_has_card": True, "is_form_submit": True}),
    ("Send", {"form_has_card": True, "is_form_submit": True}),
    ("Delete", {}), ("Change password", {}), ("Log out", {}),
])
def test_spend_delete_account_never_are(words, over):
    r = _click(words, **over)
    assert commit_class(r.target) in {"spend", "delete", "account"}
    assert act_kind(r) is None
    assert not may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) == ("ask", "hard_floor")                           # the routine run's parked card, as today


@pytest.mark.parametrize("key", ["Space", "Enter"])
@pytest.mark.parametrize("words", ["Submit", "Continue", "Accept", "Send"])
def test_a_key_on_a_card_forms_button_is_paying_and_never_reviewed(key, words):
    button = _target(words, is_form_submit=True, form_method="post", form_has_card=True)
    assert commit_class(button, key=key) == "spend"
    r = ActResolution(tool="press_key", url="https://upwork.com/pay", host="upwork.com", target=button,
                      point=(1, 1), covered_by="", nav_host="", commit=commit_class(button, key=key))
    assert act_kind(r) is None and not may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) == ("ask", "hard_floor")
    forced = replace(r, commit="submit")                                # even a resolution that says submit
    assert not may_routine_act(_ctx(), forced, "commit_click")


def test_space_on_a_card_forms_button_is_spend_and_elsewhere_unchanged():
    assert commit_class(_target("Continue", form_has_card=True, is_form_submit=True, form_method="post"), key="Space") == "spend"
    assert commit_class(_target("Submit"), key="Space") == "submit"
    assert commit_class(_target("Delete", form_has_card=True), key="Space") == "delete"


@pytest.mark.parametrize("change", [
    {"target_over": {"secret_field": True}},
    {"target_over": {"input_type": "file"}},
    {"target_over": {"in_consent": True}},
    {"target_over": {"cross_origin_frame": True}},
    {"covered_by": "Are you sure?"},
    {"text_flags": frozenset({"contact"})},
    {"text_flags": frozenset({"secret"})},
    {"refusal": "No."},
])
def test_a_password_file_consent_or_covered_control_or_text_flags_never_are(change):
    r = _click("Send", **change.get("target_over", {}))
    r = replace(r, **{k: v for k, v in change.items() if k != "target_over"})
    assert not may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) != ("do", "routine_review")


def test_a_screen_act_is_never_reviewed():
    r = replace(_click("Send"), space="screen")
    assert not may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) == ("do", "allowed")                               # D1, unchanged


def test_outside_a_routine_run_nothing_changes():
    r = _click("Send")
    assert not may_routine_act(_ctx(routine=False), r, "commit_click")
    assert _judge(r, _ctx(routine=False, cards=False)) == ("never", "needs_your_ok")   # a handoff or room
    assert _judge(r, GateContext(allowed=_ACTS, tainted=True, fence=_FENCE)) == ("never", "needs_your_ok")


def test_ask_mode_and_the_browsing_topic_keep_the_card():
    r = _click("Send")
    for ctx in (_ctx(mode="ask"), _ctx(topics=frozenset({"browsing"}))):
        assert not may_routine_act(ctx, r, "commit_click")
        assert _judge(r, ctx) == ("ask", "hard_floor")
    assert _judge(r, _ctx(topics=frozenset({"posting"}))) == ("do", "routine_review")   # locked on for everyone


def test_a_standing_permission_still_wins():
    r = _click("Post")
    covered = _ctx(permissions=(LivePermission("p1", "upwork.com", "post", 2),))
    assert _judge(r, covered) == ("do", "standing_ok")
    used_up = _ctx(permissions=(LivePermission("p1", "upwork.com", "post", 0),))
    assert _judge(r, used_up) == ("do", "routine_review")


def test_env_off_keeps_the_card(monkeypatch):
    monkeypatch.setenv(ROUTINE_REVIEWER_ENV, "off")
    r = _click("Send")
    assert not may_routine_act(_ctx(), r, "commit_click")
    assert _judge(r) == ("ask", "hard_floor")


def test_new_site_and_contact_and_secret_floors_are_unchanged():
    off_fence = replace(_click("Send"), nav_host="evil.example")
    assert floor_of(off_fence, _FENCE) == "new_site"
    assert _judge(off_fence) == ("ask", "new_site")
    box = _target("Email", kind="field", tag="input", input_type="text", editable=True)
    for flag, kind in (("contact", "contact"), ("secret", "secret")):
        typing = ActResolution(tool="type", url="https://upwork.com/", host="upwork.com", target=box, point=(1, 1),
                               covered_by="", nav_host="", commit="browsing", text_flags=frozenset({flag}))
        assert floor_of(typing, _FENCE) == kind
        assert not may_routine_act(_ctx(), typing, kind)
        assert _judge(typing) == ("ask", "hard_floor")
    assert not may_routine_act(_ctx(), _click("Send"), "typed_text")
