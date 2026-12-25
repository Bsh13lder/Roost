"""Your Allow on a "Create the bot" card counts as the create check, even after the run read web content
(owner, 2026-12-21: Chief's tainted create card said "nobody is here to ask" after Allow on 11-30)."""
from roost.approvals.executor import _tainted_refused
from roost.approvals.models import ApprovalCard, PendingCall


def _card(step: PendingCall, *, tainted: bool = True, from_skip: bool = False) -> ApprovalCard:
    return ApprovalCard(id="c1", user_id="u1", bot_id="b1", thread_id="t1", work_item_id=None, kind="ask",
                        state="open", steps=(step,), request="", tainted=tainted, session_offer=False,
                        answer_item_id=None, created_at="2026-12-21T00:00:00Z", closed_at=None, from_skip=from_skip)


CREATE = PendingCall(tool="create_bot", arguments={"name": "Tech", "job": "Fixes things"}, topic="team",
                     title="Create the bot Tech")


def test_a_tainted_create_card_runs_on_your_yes() -> None:
    assert _tainted_refused(_card(CREATE), CREATE, "approved") is False


def test_a_create_kept_as_a_skip_still_runs_only_by_do_it() -> None:
    assert _tainted_refused(_card(CREATE, from_skip=True), CREATE, "approved") is True

