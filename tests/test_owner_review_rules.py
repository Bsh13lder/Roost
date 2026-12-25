"""The owner-chat reviewer's rules at the gate (smart reviewer 2, Task 6; rulings R4.1, A1, A2, A10).

In a 1:1 run of your own chat that can show a card, apps, Connect Claude Code, a tainted claude_code and a tainted
Mac write at the mass_edit floor become ``owner_chat_review``; a connector write keeps its card. Ask me first, your own
"ask first" topic, routines, handoffs, rooms and ``ROOST_OWNER_CHAT_REVIEWER=off`` keep today's verdicts."""

from __future__ import annotations

from typing import Any

import pytest

from roost.approvals.models import ApprovalState
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.constants import MAC_WRITES_PER_RUN
from roost.owner_review.constants import OWNER_REVIEWER_ENV
from roost.owner_review.rules import OWNER_REVIEW_TOOLS, may_owner_review
from roost.standing.models import StandingState
from roost.talk.gate import GateContext, judge
from roost.talk.tool_catalog import CATALOG

_ALL = frozenset(CATALOG)
REVIEWED = ("owner_chat_review",)
CALLS: dict[str, dict[str, Any]] = {
    "install_app": {"package": "gimp", "why": "Edit the logo"},
    "remove_app": {"package": "gimp"},
    "connect_claude_code": {"why": "Fix the site's tests"},
    "sign_out_claude_code": {},
    "claude_code": {"task": "Fix the failing tests", "folder": "site"},
    "use_connector": {"connector": "search", "method": "POST", "path": "/sites", "json_body": {"name": "x"}},
    "mac_write_new": {"folder": "Notes", "path": "a.md", "text": "hello"},
    "mac_edit": {"folder": "Notes", "path": "a.md", "edits": [{"old": "a", "new": "b"}], "base_hash": "h"},
    "mac_read": {"folder": "Notes", "path": "a.md"},
    "mac_rename": {"folder": "Notes", "path": "a.md", "new_path": "b.md"},
    "mac_trash": {"folder": "Notes", "path": "a.md"},
}
ALWAYS = ("install_app", "remove_app", "connect_claude_code")


def _state(mode: str = "auto_edit", *, topics: frozenset[str] = frozenset(), cards: bool = True,
           mac_writes: int = 0, standing: StandingState | None = None) -> ApprovalState:
    return ApprovalState(mode, topics, cards, mac_writes=mac_writes, standing=standing)  # type: ignore[arg-type]


def _ctx(state: ApprovalState | None = None, *, tainted: bool = True, owner_chat: bool = True) -> GateContext:
    return GateContext(allowed=_ALL, tainted=tainted, approval=state or _state(), owner_chat=owner_chat)


def _verdict(name: str, ctx: GateContext) -> tuple[str, str]:
    verdict = judge(CATALOG[name], name, CALLS[name], ctx)
    return verdict.decision, verdict.reason


@pytest.mark.parametrize("tainted", [False, True])
@pytest.mark.parametrize("name", ALWAYS)
def test_each_tool_is_reviewed_only_in_your_own_chat_with_a_card(name, tainted):
    assert _verdict(name, _ctx(tainted=tainted)) == ("do", "owner_chat_review")
    assert _verdict(name, _ctx(tainted=tainted, owner_chat=False)) == ("ask", "hard_floor")
    no_card = judge(CATALOG[name], name, CALLS[name], _ctx(_state(cards=False), tainted=tainted))
    assert (no_card.decision, no_card.text) == ("never", NEEDS_YOUR_OK_TEXT)
    assert _verdict("claude_code", _ctx()) == ("do", "owner_chat_review")
    big = _ctx(_state(mac_writes=MAC_WRITES_PER_RUN))
    assert _verdict("mac_write_new", big) == ("do", "owner_chat_review")
    assert _verdict("mac_edit", big) == ("do", "owner_chat_review")
    # upload_picture (2026-12-06) and upload_file (2026-12-19) are judged by the screen loop itself
    # (tests/test_picture_upload_review.py, tests/test_file_upload.py)
    # mail_send (Google mail, task 5) is judged on its Send card's rows (tests/test_google_mail_send.py)
    assert OWNER_REVIEW_TOOLS == frozenset({*ALWAYS, "claude_code", "mac_write_new", "mac_edit", "upload_picture",
                                            "upload_file", "mail_send", "fetch_file"})


@pytest.mark.parametrize("name", ALWAYS)
def test_ask_mode_and_the_programs_or_files_topic_keep_the_card(name):
    assert _verdict(name, _ctx(_state("ask"))) == ("ask", "hard_floor")
    assert _verdict("claude_code", _ctx(_state("ask"))) == ("ask", "hard_floor")
    programs = _state(topics=frozenset({"programs"}))
    assert _verdict(name, _ctx(programs)) == ("ask", "hard_floor")
    assert _verdict("claude_code", _ctx(programs)) == ("ask", "hard_floor")
    files = _state(topics=frozenset({"files"}), mac_writes=MAC_WRITES_PER_RUN)
    assert _verdict("mac_write_new", _ctx(files)) == ("ask", "hard_floor")
    assert _verdict("mac_edit", _ctx(files)) == ("ask", "hard_floor")
    assert _verdict("mac_write_new", _ctx(_state("ask", mac_writes=MAC_WRITES_PER_RUN))) == ("ask", "hard_floor")


@pytest.mark.parametrize("name", ALWAYS)
def test_show_me_a_plan_keeps_every_card_too(name):
    assert _verdict(name, _ctx(_state("plan"))) == ("ask", "hard_floor")
    assert _verdict("claude_code", _ctx(_state("plan"))) == ("ask", "hard_floor")
    assert _verdict("mac_edit", _ctx(_state("plan", mac_writes=MAC_WRITES_PER_RUN))) == ("ask", "hard_floor")
    assert _verdict("mac_write_new", _ctx(_state("plan", mac_writes=MAC_WRITES_PER_RUN))) == ("ask", "hard_floor")


@pytest.mark.parametrize("tainted", [False, True])
def test_a_connector_write_always_keeps_its_card(tainted):
    """Owner rule: a write to a service with your key may pay or move money, so you always answer it yourself."""
    assert _verdict("use_connector", _ctx(tainted=tainted)) == ("ask", "hard_floor")
    assert not may_owner_review("use_connector", _ctx(tainted=tainted), floor="posting")
    assert "use_connector" not in OWNER_REVIEW_TOOLS


def test_sign_out_vault_password_and_mac_read_rename_trash_are_unchanged():
    for tainted in (False, True):
        assert _verdict("sign_out_claude_code", _ctx(tainted=tainted)) == ("ask", "hard_floor")
    assert _verdict("mac_read", _ctx()) == ("ask", "mac_read_asks")
    assert _verdict("mac_rename", _ctx()) == ("never", "tainted_change")
    assert _verdict("mac_trash", _ctx()) == ("never", "tainted_change")
    vault = judge(CATALOG["use_vault_password"], "use_vault_password", {"index": 3}, _ctx())
    assert vault.reason != "owner_chat_review"
    read = {"connector": "search", "method": "GET", "path": "/sites"}
    assert judge(CATALOG["use_connector"], "use_connector", read, _ctx()).reason == "allowed"
    secret = {**CALLS["mac_write_new"], "text": "sk-live-0123456789abcdefABCDEF"}
    big = _ctx(_state(mac_writes=MAC_WRITES_PER_RUN))
    assert judge(CATALOG["mac_write_new"], "mac_write_new", secret, big).reason == "hard_floor"   # secret floor first


@pytest.mark.parametrize("mode", ["auto_edit", "plan"])
def test_clean_claude_code_still_runs_with_no_review(mode):
    assert _verdict("claude_code", _ctx(_state(mode), tainted=False)) == ("do", "allowed")
    assert _verdict("claude_code", _ctx(_state(mode), tainted=False, owner_chat=False)) == ("do", "allowed")
    assert not may_owner_review("claude_code", _ctx(_state(mode), tainted=False), floor=None)


def test_a_mac_write_is_reviewed_only_at_the_mass_edit_floor_when_tainted():
    assert _verdict("mac_write_new", _ctx()) == ("do", "tainted_create")
    assert _verdict("mac_edit", _ctx()) == ("do", "tainted_mac_edit")
    clean = _ctx(_state(mac_writes=MAC_WRITES_PER_RUN), tainted=False)
    assert _verdict("mac_write_new", clean) == ("ask", "hard_floor")
    assert _verdict("mac_edit", clean) == ("ask", "hard_floor")
    for floor in ("secret", "posting", None):
        assert not may_owner_review("mac_edit", _ctx(_state(mac_writes=MAC_WRITES_PER_RUN)), floor=floor)


def test_env_off_keeps_every_card(monkeypatch):
    monkeypatch.setenv(OWNER_REVIEWER_ENV, "off")
    for name in ALWAYS:
        assert _verdict(name, _ctx()) == ("ask", "hard_floor")
    assert _verdict("claude_code", _ctx()) == ("ask", "hard_floor")
    assert _verdict("mac_edit", _ctx(_state(mac_writes=MAC_WRITES_PER_RUN))) == ("ask", "hard_floor")
    monkeypatch.setenv(OWNER_REVIEWER_ENV, "on")
    assert _verdict("install_app", _ctx()) == ("do", "owner_chat_review")


def test_a_routine_handoff_or_room_keeps_the_card_or_refusal():
    routine = _state(standing=StandingState("r1", "Tidy", (), "2026-11-25"))
    for name in ALWAYS:
        assert _verdict(name, _ctx(routine)) == ("ask", "hard_floor")              # a routine run: today's card
        assert _verdict(name, _ctx(owner_chat=False)) == ("ask", "hard_floor")      # a handoff or room with a card
        none = judge(CATALOG[name], name, CALLS[name], _ctx(_state(cards=False), owner_chat=False))
        assert none.decision == "never"                                             # no card: never, as today
    assert _verdict("claude_code", _ctx(routine)) == ("ask", "hard_floor")
    assert _verdict("claude_code", _ctx(owner_chat=False)) == ("ask", "hard_floor")
    big = _state(mac_writes=MAC_WRITES_PER_RUN, standing=StandingState("r1", "Tidy", (), "2026-11-25"))
    assert _verdict("mac_edit", _ctx(big)) == ("ask", "hard_floor")
