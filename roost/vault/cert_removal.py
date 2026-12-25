"""``CertRemoval``: an installed certificate leaves the bot's computer (Vault: certificates C5,
docs/plans/2026-12-03-roost-vault-certificates.md).

- ``after_run`` (the runner's hook after each of the bot's runs): like a sign-in's "No, this time" clear
  (``roost/signin/service.py``), the install waits for the whole task. While the work item the Yes continues is
  queued or running (or not queued yet: the Yes installs before it queues that item), the bot has other queued work,
  or it has an open Ask, Proposal, options or Stuck card, nothing is removed.
- ``sweep(now)`` (the scheduler, ``CertSweepJob``): every install older than ``VAULT_CERT_INSTALL_MAX_MIN``.
- ``at_boot``: every install left when the gateway starts.

Removing is the keeper's ``remove`` (security review, 2026-12-03): it clears the NSS database and the policy as
belt and braces, then stops the computer through its manager, so the home and policy tmpfs go with the key, any copy
of it and the scratch folder. A paused computer is stopped the same way and a stopped one has nothing left, so once
the keeper says it is done the row goes; any failure keeps it for the next try. No browser restart is needed: the
next page call starts the computer again. Logs carry ids and error type names only, never a certificate's label,
holder or bundle."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Final

from roost.approvals.store import ApprovalStore
from roost.bots.store import BotStore
from roost.desk import DeskAsleep, DeskUnavailable
from roost.stuck.store import StuckStore
from roost.vault.cert_keeper import CertKeeperLike
from roost.vault.certificates import CertInstall, VaultCertificateStore
from roost.work.models import WorkState
from roost.work.queue import WorkQueue

logger = logging.getLogger(__name__)

_STILL_RUNNING: Final = frozenset({WorkState.QUEUED, WorkState.CLAIMED})
_FAILED: Final = (DeskAsleep, DeskUnavailable)


class CertRemoval:
    def __init__(self, store: VaultCertificateStore, keeper: CertKeeperLike, bots: BotStore, queue: WorkQueue,
                 approvals: ApprovalStore, stuck: StuckStore) -> None:
        self._store = store
        self._keeper = keeper
        self._bots = bots
        self._queue = queue
        self._approvals = approvals
        self._stuck = stuck

    async def after_run(self, user_id: str, bot_id: str) -> None:
        """Never raises: a failure is logged and the sweep tries again."""
        try:
            install = await self._store.install_for(user_id, bot_id)
            if install is not None and not await self._task_goes_on(install):
                await self.remove(install)
        except Exception as exc:  # noqa: BLE001 - the run is over; the sweep and the boot try again
            logger.warning("Removing the certificate of bot %s after its run failed: %s", bot_id, type(exc).__name__)

    async def sweep(self, now: datetime, user_id: str | None = None) -> int:
        """Installs past ``VAULT_CERT_INSTALL_MAX_MIN`` (only ``user_id``'s when given); how many were removed."""
        due = await self._store.installs_due(now)
        return await self._remove_all(tuple(i for i in due if user_id is None or i.user_id == user_id))

    async def at_boot(self) -> int:
        """Gateway boot: every install left by a process that stopped."""
        return await self._remove_all(await self._store.all_installs())

    async def _remove_all(self, installs: tuple[CertInstall, ...]) -> int:
        removed = 0
        for install in installs:
            try:
                removed += int(await self.remove(install))
            except Exception as exc:  # noqa: BLE001 - one bot's failure stops no other
                logger.warning("Removing the certificate of bot %s failed: %s", install.bot_id, type(exc).__name__)
        return removed

    async def remove(self, install: CertInstall) -> bool:
        """True when the row went; False keeps it for the next try."""
        if await self._bots.get(install.user_id, install.bot_id) is None:
            logger.warning("Bot %s is gone; dropping its certificate install", install.bot_id)
            return await self._store.drop_install(install.user_id, install.bot_id)
        try:
            await self._keeper.remove_certificate(install.bot_id)
        except _FAILED as exc:
            logger.warning("Could not remove the certificate of bot %s yet: %s", install.bot_id, type(exc).__name__)
            return False
        logger.info("Removed the certificate of bot %s", install.bot_id)
        return await self._store.drop_install(install.user_id, install.bot_id)

    async def _task_goes_on(self, install: CertInstall) -> bool:
        user_id, bot_id = install.user_id, install.bot_id
        return (await self._item_pending(user_id, install.clear_after_item_id)
                or await self._queue.first_queued(user_id, bot_id) is not None
                or await self._approvals.open_for_bot(user_id, bot_id) is not None
                or await self._stuck.open_for_bot(user_id, bot_id) is not None)

    async def _item_pending(self, user_id: str, item_id: str | None) -> bool:
        if not item_id:
            return False
        item = await self._queue.get(user_id, item_id)
        return item is None or item.state in _STILL_RUNNING


class CertSweepJob:
    """A scheduler job (``roost/routines/models.py`` ``Job``): each tick, this user's installs past their limit."""

    name = "cert_sweep"
    builtin: str | None = None

    def __init__(self, removal: CertRemoval) -> None:
        self._removal = removal

    async def run(self, user_id: str, now: datetime) -> None:
        await self._removal.sweep(now, user_id)

    async def fire(self, user_id: str, routine, slot: datetime) -> None:
        """No built-in routine is this job's."""
