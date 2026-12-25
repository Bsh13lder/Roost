"""Vault: certificates C5 (docs/plans/2026-12-03-roost-vault-certificates.md): an installed certificate is removed
from the bot's computer once the task the Yes continued is done, by the scheduler's sweep after
``VAULT_CERT_INSTALL_MAX_MIN`` at the latest, and at gateway boot. Removing is the keeper stopping the computer
(security review, 2026-12-03: its tmpfs, with the key, goes); once the keeper says so the row goes, a paused or
stopped computer too. A failure keeps the row for the next try. No Docker."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest

from roost.approvals.store import ApprovalStore
from roost.bots.models import BotDraft, BotPatch
from roost.bots.store import BotStore
from roost.config import load_config
from roost.constants import VAULT_CERT_INSTALL_MAX_MIN
from roost.db.connection import init_db
from roost.gateway.auth import register_user
from roost.stuck.store import StuckStore
from roost.talk.store import TalkStore
from roost.vault.cert_file import open_certificate
from roost.vault.cert_keeper import FakeCertKeeper
from roost.vault.cert_removal import CertRemoval, CertSweepJob
from roost.vault.certificates import NewCertificate, VaultCertificateStore
from roost.work.models import ORIGIN_YOU, WorkDraft, WorkKind
from roost.work.queue import WorkQueue
from cert_helpers import P12_PASSWORD, make_p12
from cu_run_helpers import AVATAR


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


class _Rig:
    def __init__(self, cfg, user_id: str, bot_id: str, cert_id: str) -> None:
        self.cfg, self.user_id, self.bot_id, self.cert_id = cfg, user_id, bot_id, cert_id
        self.store = VaultCertificateStore(cfg)
        self.keeper = FakeCertKeeper()
        self.queue = WorkQueue(cfg)
        self.removal = CertRemoval(self.store, self.keeper, BotStore(cfg), self.queue, ApprovalStore(cfg),
                                   StuckStore(cfg))

    async def install(self, item: str | None = None) -> None:
        await self.store.record_install(self.user_id, self.bot_id, self.cert_id, item)
        self.keeper.installed = {self.bot_id: ("gob.es",)}

    async def row(self):
        return await self.store.install_for(self.user_id, self.bot_id)

    def verbs(self) -> list[str]:
        return [made.verb for made in self.keeper.calls]


async def _rig(cfg, username: str = "alice") -> _Rig:
    user = await register_user(cfg, username, "pw-123456")
    bots = BotStore(cfg)
    bot = await bots.create(user.id, BotDraft(name="Clerk", job="papers", instructions="", avatar=AVATAR))
    await bots.update(user.id, bot.id, BotPatch(computer="linux"))
    opened = open_certificate(make_p12(), P12_PASSWORD)
    cert = await VaultCertificateStore(cfg).save(user.id, NewCertificate("FNMT", ("gob.es",), opened))
    return _Rig(cfg, user.id, bot.id, cert.id)


async def test_after_the_run_with_no_item_it_is_removed(cfg):
    rig = await _rig(cfg)
    await rig.install()
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert rig.verbs() == ["remove"] and rig.keeper.installed == {}
    assert await rig.row() is None


async def test_it_stays_while_the_continued_task_is_queued_then_goes_when_it_is_done(cfg):
    rig = await _rig(cfg)
    thread = await TalkStore(cfg).create_thread(rig.user_id, rig.bot_id)
    item = await rig.queue.enqueue(rig.user_id, WorkDraft(bot_id=rig.bot_id, thread_id=thread.id,
                                                          kind=WorkKind.MESSAGE, origin=ORIGIN_YOU, body="go on"))
    await rig.install(item.id)
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert rig.verbs() == [] and await rig.row() is not None
    await rig.queue.claim_batch(rig.user_id, rig.bot_id, "run-9")
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert rig.verbs() == []                       # still running
    await rig.queue.complete(rig.user_id, "run-9", "done", False)
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert rig.verbs() == ["remove"] and await rig.row() is None


async def test_an_item_not_queued_yet_keeps_it_until_the_sweep(cfg):
    rig = await _rig(cfg)
    await rig.install("item-not-queued-yet")     # the Yes installs before its continue item is queued
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert rig.verbs() == [] and await rig.row() is not None
    now = datetime.now(timezone.utc)
    assert await rig.removal.sweep(now) == 0
    assert await rig.removal.sweep(now + timedelta(minutes=VAULT_CERT_INSTALL_MAX_MIN + 1)) == 1
    assert rig.verbs() == ["remove"] and await rig.row() is None


async def test_the_sweep_job_sweeps_only_its_own_users_installs(cfg):
    rig = await _rig(cfg)
    other = await _rig(cfg, "bob")
    await rig.install("x")
    await other.store.record_install(other.user_id, other.bot_id, other.cert_id, "y")
    job = CertSweepJob(rig.removal)
    assert job.builtin is None
    await job.run(rig.user_id, datetime.now(timezone.utc) + timedelta(minutes=VAULT_CERT_INSTALL_MAX_MIN + 1))
    assert await rig.row() is None and await other.row() is not None


async def test_at_boot_every_install_left_is_removed(cfg):
    rig = await _rig(cfg)
    await rig.install("item-of-a-run-that-died")
    assert await rig.removal.at_boot() == 1
    assert rig.verbs() == ["remove"] and await rig.row() is None


async def test_a_keeper_failure_keeps_the_row_and_logs_no_secret(cfg, caplog):
    rig = await _rig(cfg)
    await rig.install()
    rig.keeper.fail = True
    with caplog.at_level(logging.WARNING):
        await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert await rig.row() is not None
    assert "PRIVATE KEY" not in caplog.text and "FNMT" not in caplog.text and rig.bot_id in caplog.text
    rig.keeper.fail = False
    assert await rig.removal.at_boot() == 1 and await rig.row() is None


async def test_a_paused_or_stopped_computer_is_removed_too(cfg):
    """The keeper stops a paused computer and has nothing to do for a stopped one: either way the row goes."""
    rig = await _rig(cfg)
    await rig.install()
    rig.keeper.asleep = True
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert rig.verbs() == ["remove"] and await rig.row() is None


async def test_a_retired_bots_row_is_dropped(cfg):
    rig = await _rig(cfg)
    await rig.install()
    await BotStore(cfg).delete(rig.user_id, rig.bot_id)
    await rig.removal.after_run(rig.user_id, rig.bot_id)
    assert await rig.row() is None


async def test_after_run_never_raises(cfg, monkeypatch):
    rig = await _rig(cfg)

    async def boom(*_):
        raise RuntimeError("db gone")
    monkeypatch.setattr(rig.store, "install_for", boom)
    await rig.removal.after_run(rig.user_id, rig.bot_id)
