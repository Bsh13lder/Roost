"""Vault: certificates end to end on a scripted gateway's parts (C3–C5): your message, the bot's look and
``use_certificate`` park an Ask card; your Yes (through ``ApprovalService`` and ``ScreenReruns``) installs it,
restarts the browser and posts the chat line; when the run that Yes continued ends, it is removed. No real model."""

from __future__ import annotations

from typing import Any

import pytest

from roost.approvals.executor import ApprovedCalls
from roost.approvals.models import BotApproval
from roost.approvals.service import ApprovalService
from roost.approvals.sessions import SessionOks
from roost.approvals.store import ApprovalStore
from roost.approvals.wiring import ApprovalWiring
from roost.bots.models import BotDraft, BotPatch
from roost.bots.status import ActivityBoard
from roost.bots.store import BotStore
from roost.computer_use.cert_use import CERT_LINE, CERT_TOOL, INSTALLED_TEXT
from roost.computer_use.reruns import ScreenReruns
from roost.computer_use.session import ComputerUseLease
from roost.config import load_config
from roost.db.connection import init_db
from roost.desk import DeskFactory
from roost.desk.control import ControlLock
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.llm.scripted_team import ScriptedTeamModel
from roost.llm.types import ToolCallRequested, TurnDone
from roost.stuck.store import StuckStore
from roost.talk.domain_tools import build_domain_tools
from roost.talk.gate import Gate
from roost.talk.runner import TurnRunner
from roost.talk.store import TalkStore
from roost.vault.cert_file import open_certificate
from roost.vault.cert_keeper import FakeCertKeeper
from roost.vault.cert_removal import CertRemoval
from roost.vault.certificates import NewCertificate, VaultCertificateStore
from roost.work.models import ORIGIN_YOU, WorkDraft, WorkKind
from roost.work.queue import WorkQueue
from cert_helpers import HOLDER, P12_PASSWORD, make_p12
from cu_run_helpers import AVATAR
from team_helpers import RecordingModel, say, wait_idle

HOST = "sede.dgt.gob.es"
_PAGE = script([("login", FakeScreenState(
    url=f"https://{HOST}/acceso", title="Acceso", text="Acceder con certificado digital",
    targets=(fake_target("button", "Certificado", 100, 100, tag="button"),)))])
MESSAGE = f"Sign in to {HOST} with my certificate and check my points"


@pytest.fixture
async def cfg(monkeypatch):
    monkeypatch.setattr("roost.desk.ready.CU_READY_STABLE_MS", 0)
    config = load_config()
    await init_db(config)
    return config


def _tool(name: str, **arguments: Any):
    return [ToolCallRequested(id=f"c-{name}", name=name, arguments=arguments), TurnDone("tool_use")]


async def test_ask_yes_install_then_removed_when_the_task_ends(cfg):
    user = await register_user(cfg, "alice", "pw-123456")
    bots, talk, events, desks = BotStore(cfg), TalkStore(cfg), EventHub(cfg), DeskFactory(cfg)
    bot = await bots.create(user.id, BotDraft(name="Clerk", job="papers", instructions="", avatar=AVATAR))
    await bots.update(user.id, bot.id, BotPatch(computer="linux"))
    await bots.set_approval(user.id, bot.id, BotApproval("auto_edit", frozenset()), auto_review=True)
    desk = desks.for_bot(bot.id, "linux")
    await desk.start_browser()
    desk.serve_screen(_PAGE)
    certs = VaultCertificateStore(cfg)
    await certs.save(user.id, NewCertificate("FNMT", ("gob.es",), open_certificate(make_p12(), P12_PASSWORD)))
    store, sessions, leases, control = ApprovalStore(cfg), SessionOks(), ComputerUseLease(), ControlLock()
    keeper = FakeCertKeeper()
    removal = CertRemoval(certs, keeper, bots, WorkQueue(cfg), store, StuckStore(cfg))
    model = RecordingModel(ScriptedTeamModel({"Clerk": [
        _tool("look"), _tool(CERT_TOOL), say("Asked."), say("Signed in.")]}))
    runner = TurnRunner(cfg, bots, talk, events, desks, model, ActivityBoard(),
                        approvals=ApprovalWiring(store, sessions), domain=build_domain_tools(cfg, events),
                        control=control, cu_leases=leases, certs=removal)
    gate = Gate(cfg)
    executor = ApprovedCalls(runner.domain, gate, talk, events, screen=ScreenReruns(
        cfg, bots, desks, gate, events, leases, control, talk=talk, cert_keeper=keeper))
    service = ApprovalService(store, talk, events, runner, executor, sessions)
    thread = await talk.create_thread(user.id, bot.id)
    message = await talk.add_message(user.id, thread.id, "user", MESSAGE)
    await runner.submit(user.id, WorkDraft(bot_id=bot.id, thread_id=thread.id, kind=WorkKind.MESSAGE,
                                           origin=ORIGIN_YOU, body=MESSAGE, message_id=message.id))
    await wait_idle(runner)

    (card,) = await store.list_open(user.id)          # Auto-edit, your own chat: still a card
    assert card.steps[0].tool == CERT_TOOL and keeper.calls == ()
    await service.answer(user.id, card.id, "yes")
    await wait_idle(runner)

    assert [made.verb for made in keeper.calls] == ["install", "remove"]
    assert desk.open_page_calls[-1] == f"https://{HOST}/acceso" and await certs.install_for(user.id, bot.id) is None
    bodies = [m.body for m in await talk.list_messages(user.id, thread.id)]
    assert CERT_LINE.format(host=HOST) in bodies
    assert any(INSTALLED_TEXT.format(sites="gob.es") in body for body in bodies)
    everything = " ".join(bodies) + repr(card)
    assert "PRIVATE KEY" not in everything and P12_PASSWORD not in everything
    assert HOLDER not in " ".join(bodies)
