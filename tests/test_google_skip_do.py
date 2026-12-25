"""Do it on a kept skip of a skip-only tool (final review, Important 1): a tainted routine's ``mail_trash``,
``mail_send`` or ``drive_share`` is kept as a skip with its prepared card step (rows plus the stored ids or bytes),
and the owner's Do it runs exactly that step; the model's raw arguments never run. Always for this routine is never
offered for these tools (the guard keeps them as skips before any consent is read). Google is the scripted
``MockTransport``; no model is real."""

from __future__ import annotations

import json

import pytest

from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import PendingCall
from roost.approvals.rows import with_rows
from roost.constants import DRIVE_FOLDER_MIME
from roost.google.accounts_pick import drive_id
from roost.routine_review.models import may_allow, skip_out
from roost.routine_review.service import RoutineReviewService, SkipNoAlways, SkipUnreadable, runnable
from roost.routine_review.store import RoutineReviewStore
from roost.routines.models import RoutineDraft
from roost.routines.schedule import parse_schedule
from roost.routines.store import RoutineStore
from roost.talk.gate import Gate
from roost.talk.store import TalkStore

import test_google_drive as drive_t
import test_google_mail_changes as sort_t
import test_google_mail_send as send_t


async def _kept(world, step: PendingCall):
    """A routine of ``world``'s bot and a skip of it that keeps ``step``; the service that runs it."""
    talk = TalkStore(world.cfg)
    routines = RoutineStore(world.cfg, talk)
    schedule = parse_schedule({"kind": "times", "days": [1, 2, 3, 4, 5, 6, 7], "times": ["08:00"]})
    routine = await routines.create(world.user.id, RoutineDraft(
        bot_id=world.bot.id, name="Inbox", instructions="Tidy my inbox.", schedule=schedule, created_by="user",
        tainted=True))
    store = RoutineReviewStore(world.cfg)
    skip = await store.add_skip(world.user.id, bot_id=world.bot.id, routine_id=routine.id, run_id="run-1",
                                thread_id=world.thread.id, step=step)
    executor = ApprovedCalls(world.domain, Gate(world.cfg), talk, world.events)
    return skip, RoutineReviewService(store, executor, world.events, routines)


def _shown(step) -> PendingCall:
    assert isinstance(step, PendingCall)
    shown = with_rows(step)
    assert shown is not None and shown.rows
    return shown


async def _no_always(service: RoutineReviewService, world, skip) -> None:
    out = skip_out(skip)
    assert out.can_do and not out.may_allow and not may_allow(skip)
    with pytest.raises(SkipNoAlways):
        await service.allow_and_do(world.user.id, skip.id)


async def test_do_on_a_trash_skip_trashes_exactly_the_stored_mails():
    world = await sort_t._world()
    ids = await world.ids(5)
    step = _shown(await world.domain.prepare("mail_trash", {"ids": ids[:3]}, world.ctx()))
    skip, service = await _kept(world, step)
    assert runnable(skip)
    await _no_always(service, world, skip)
    done = await service.do(world.user.id, skip.id)
    assert done is not None and done.skip.state == "done", done
    assert all("TRASH" in world.labels(n) for n in range(3))
    assert all("TRASH" not in world.labels(n) for n in range(3, 5))


async def test_a_trash_skip_of_the_models_raw_arguments_never_runs():
    world = await sort_t._world()
    ids = await world.ids(2)
    raw = PendingCall(tool="mail_trash", arguments={"ids": ids}, topic="mail", title="Trash")
    skip, service = await _kept(world, with_rows(raw) or raw)
    assert not runnable(skip) and not skip_out(skip).can_do
    with pytest.raises(SkipUnreadable):
        await service.do(world.user.id, skip.id)
    assert not world.writes()


async def test_do_on_a_send_skip_sends_the_stored_bytes():
    world = await send_t._world()
    step = _shown(await world.domain.prepare("mail_send", send_t.LUNCH, world.ctx()))
    stored = step.arguments["raw"]
    skip, service = await _kept(world, step)
    assert runnable(skip)
    await _no_always(service, world, skip)
    done = await service.do(world.user.id, skip.id)
    assert done is not None and done.skip.state == "done", done
    [posted] = world.posts("/messages/send")
    assert json.loads(posted.content) == {"raw": stored}
    raw = PendingCall(tool="mail_send", arguments=dict(send_t.LUNCH), topic="mail", title="Send")
    unread, _ = await _kept(world, with_rows(raw) or raw)
    assert not runnable(unread)


async def test_do_on_a_share_skip_shares_as_stored():
    drive = drive_t.FakeDrive()
    root = drive.add("Roost", DRIVE_FOLDER_MIME, properties=drive_t.ROOT_PROPS)
    file_id = drive.add("contract.pdf", "application/pdf", drive_t._pdf("x"), parent=root)
    world = await drive_t._world(drive=drive)
    args = {"id": drive_id(await drive_t._account(world), file_id), "email": "lawyer@example.com",
            "role": "commenter"}
    step = _shown(await world.domain.prepare("drive_share", args, await world.ctx()))
    skip, service = await _kept(world, step)
    assert runnable(skip)
    await _no_always(service, world, skip)
    done = await service.do(world.user.id, skip.id)
    assert done is not None and done.skip.state == "done", done
    [made] = drive.state.permissions
    assert made["file_id"] == file_id
    assert made["body"] == {"type": "user", "role": "commenter", "emailAddress": "lawyer@example.com"}
    raw = PendingCall(tool="drive_share", arguments=args, topic="files", title="Share")
    unread, _ = await _kept(world, with_rows(raw) or raw)
    assert not runnable(unread)
