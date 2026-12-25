"""fetch_file at the gate (get it and send it to me, task 2): it always asks at the ``download`` floor, the owner-chat
reviewer may judge it in your own chat, a clean routine shows the card (it waits for you), a tainted routine or chain
run keeps a skip with no model call (Do it runs exactly the prepared step, never Always), and a run with no card is
never. Its registrations: the core group, helpers never, a plain step line, the rows and the secret check."""

from __future__ import annotations

import pytest

from roost.approvals import floor, topics
from roost.approvals.executor import ApprovedCalls
from roost.approvals.floor import has_secret, mail_content
from roost.approvals.models import ApprovalState, PendingCall
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.fetch_file.models import StoredFetch
from roost.owner_review.rules import OWNER_REVIEW_FLOORS, OWNER_REVIEW_TOOLS
from roost.routine_review.guard import FETCH_SKIP_TEXT, RoutinePage, RoutineReviewGuard
from roost.routine_review.models import may_allow, skip_out
from roost.routine_review.rules import ROUTINE_SKIP_ONLY_TOOLS
from roost.routine_review.service import RoutineReviewService, SkipNoAlways, runnable
from roost.routine_review.skip_only import prepared_skip_only
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.standing.models import StandingState
from roost.talk.gate import Gate, GateContext, judge
from roost.talk.plain_steps import plain_step
from roost.talk.store import TalkStore
from roost.talk.tool_catalog import CATALOG
from roost.talk.tool_groups import CORE_TOOLS
from roost.talk.tools import helper_tool_names
from roost.talk.verdict import Verdict

import test_fetch_file as fetch_t

ARGS = {"url": fetch_t.URL}
_ROUTINE = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True,
                         standing=StandingState(routine_id="r1", instructions="x", permissions=(), today="2026-12-19"))


def _ctx(**over) -> GateContext:
    fields: dict[str, object] = dict(allowed=frozenset(CATALOG), tainted=False, owner_chat=True,
                                     approval=ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True))
    fields.update(over)
    return GateContext(**fields)  # type: ignore[arg-type]


def _judge(ctx: GateContext) -> Verdict:
    return judge(CATALOG["fetch_file"], "fetch_file", ARGS, ctx)


@pytest.mark.parametrize("tainted", [False, True])
def test_your_own_chat_goes_to_the_reviewer_clean_or_tainted(tainted):
    assert _judge(_ctx(tainted=tainted)) == Verdict("do", "owner_chat_review")


@pytest.mark.parametrize("mode", ["ask", "plan"])
def test_ask_me_first_and_show_me_a_plan_keep_the_card(mode):
    assert _judge(_ctx(approval=ApprovalState(mode, frozenset(), True))) == Verdict("ask", "hard_floor")
    files_first = ApprovalState("auto_edit", frozenset({"files"}), True)
    assert _judge(_ctx(approval=files_first)) == Verdict("ask", "hard_floor")


def test_clean_routine_fetch_card():
    assert _judge(_ctx(owner_chat=False, approval=_ROUTINE)) == Verdict("ask", "hard_floor")


def test_handoff_fetch_needs_ok():
    no_cards = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=False)
    for ctx in (_ctx(owner_chat=False, chain=True, approval=no_cards), _ctx(owner_chat=False, approval=None)):
        verdict = _judge(ctx)
        assert (verdict.decision, verdict.text) == ("never", NEEDS_YOUR_OK_TEXT)


class NoModel:
    async def stream(self, request):   # pragma: no cover - the skip asks no model
        raise AssertionError("the reviewer was asked")
        yield


async def _kept(world, step: PendingCall):
    talk = TalkStore(world.cfg)
    routines = RoutineStore(world.cfg, talk)
    schedule = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["08:00"]})
    routine = await routines.create(world.user.id, RoutineDraft(
        bot_id=world.bot.id, name="Invoices", instructions="Get my invoices.", schedule=schedule, created_by="user",
        tainted=True))
    store = RoutineReviewStore(world.cfg)
    skip = await store.add_skip(world.user.id, bot_id=world.bot.id, routine_id=routine.id, run_id="run-1",
                                thread_id=world.thread.id, step=step)
    executor = ApprovedCalls(world.domain, Gate(world.cfg), talk, world.events)
    return skip, RoutineReviewService(store, executor, world.events, routines)


async def test_tainted_routine_fetch_is_kept_skip():
    for tainted in (_ctx(owner_chat=False, tainted=True, approval=_ROUTINE),
                    _ctx(owner_chat=False, tainted=True, chain=True)):
        assert _judge(tainted) == Verdict("do", "routine_review")
    world = await fetch_t._world()
    world.desk.serve_file(fetch_t.URL, fetch_t.PDF)
    step = await world.domain.prepare("fetch_file", ARGS, world.ctx(tainted=True))
    assert isinstance(step, PendingCall) and step.rows and prepared_skip_only(step)

    async def page():
        return RoutinePage("Get my invoices", (), (), step)

    tainted = _ctx(owner_chat=False, tainted=True, approval=_ROUTINE)
    verdict = await RoutineReviewGuard(NoModel()).confirm(Verdict("do", "routine_review"), "fetch_file", tainted, page)
    assert verdict.reason == "routine_skipped" and verdict.step is step and verdict.text == FETCH_SKIP_TEXT
    skip, service = await _kept(world, step)
    assert runnable(skip)
    out = skip_out(skip)
    assert out.can_do and not out.may_allow and not may_allow(skip)
    with pytest.raises(SkipNoAlways):
        await service.allow_and_do(world.user.id, skip.id)
    done = await service.do(world.user.id, skip.id)
    assert done is not None and done.skip.state == "done", done
    assert world.desk.fetch_calls == [fetch_t.URL]
    [meta] = await world.bot_files()
    assert meta.source == "bot"
    raw = PendingCall(tool="fetch_file", arguments=ARGS, topic="files", title="Download")
    assert not prepared_skip_only(raw)


def test_registered_like_the_other_asking_tools():
    tool = CATALOG["fetch_file"]
    assert tool.kind == "write_create" and tool.asks_always
    assert tool.spec.description == ("Download one file from a link and send it to the user in this chat. Only when "
                                     "the user asked for the file. Not for reading a page (use fetch_text).")
    state = ApprovalState(mode="auto_edit", ask_topics=frozenset(), cards=True)
    assert floor.hard_floor("fetch_file", ARGS, state) == "download"
    assert topics.topic_of("fetch_file") == "files" and "fetch_file" in topics.ASK_WHEN_TAINTED_TOOLS
    assert "fetch_file" in OWNER_REVIEW_TOOLS and "download" in OWNER_REVIEW_FLOORS
    assert "fetch_file" in ROUTINE_SKIP_ONLY_TOOLS
    assert "fetch_file" in CORE_TOOLS and "fetch_file" not in helper_tool_names(frozenset(CATALOG))
    assert plain_step("fetch_file", ARGS).line == "Downloaded a file"


def test_a_token_in_the_link_is_not_a_secret_but_one_in_the_name_is():
    link = {"url": "https://example.com/dl?sig=sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789", "name": "a.pdf",
            "site": "example.com"}
    assert StoredFetch.model_validate(link).url == link["url"]
    assert not has_secret(mail_content("fetch_file", link))
    assert has_secret(mail_content("fetch_file", {**link, "name": "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"}))
