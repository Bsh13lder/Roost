"""``use_certificate`` (owner, 2026-12-03, docs/plans/2026-12-03-roost-vault-certificates.md C3, C4).

On a page inside the run's site fence that asks for a digital certificate, the bot calls ``use_certificate`` with
nothing: Roost reads the page's host and picks the owner's saved certificate that serves it (Vault: certificates;
the one used last, else the first saved). The run always parks on an Ask card, in every approval mode, with no
Always and no reviewer. A routine run's card waits for the next run (at least an hour), then counts as a No
(``roost/talk/run_approval.py``); a handoff or room run, which can park no card, is told it needs your OK. Yes runs
the stored call (``cert_rerun``): the same site on the page, the same certificate still serving it with the same
Use on sites the card showed, then Roost (never the model) re-packs it under a one-time password, records the
install for its removal after the task (``roost/vault/cert_removal.py``) and has the keeper install it with its
auto-select policy. The keeper stops and starts the computer first, so Brave starts fresh on the next page call
and reads it; Roost then opens the same page again. The model never sees the key, the file, the bundle or any
password: its results say only what happened. A ``ComputerUse`` mixin; a free screen act (``CU_FREE_ACT_TOOLS``).

Security review (2026-12-03): the NSS database is readable by the computer's own user, which every other app the
bot opens runs as. So while this bot has an install row (``browser_only``), ``open_app`` opens only the browser and
no look or act reaches a window other than Brave's (``roost/computer_use/runner_desktop.py`` asks before both)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Final

from roost.approvals.models import ArgRow, PendingCall, StepOutcome
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.bots.store import BotStore
from roost.computer_use import session as loop
from roost.computer_use.models import ActResolution, CertificateIn, resolution_to_json
from roost.computer_use.outcome import CuOutcome
from roost.desk import DeskAsleep, DeskUnavailable
from roost.desk.cdp import CdpClientError
from roost.desk.stuck import host_of_url
from roost.desk.url_policy import UrlBlocked
from roost.talk.gate import GateContext
from roost.vault.cert_file import CertificateRefused, repack
from roost.vault.cert_keeper import CertKeeperLike
from roost.vault.certificates import CertificateBundle, CertificateNotFound, SavedCertificate, VaultCertificateStore
from roost.vault.models import normalise_host
from roost.vault.passwords import host_serves

logger = logging.getLogger(__name__)

CERT_TOOL: Final = "use_certificate"
CERT_AUDIT_ACTION: Final = "certificate_installed"
_LINUX: Final = "linux"
CERT_ROW, SITE_ROW, ALLOWED_ROW, UNTIL_ROW, CERT_ID = "certificate", "site", "allowed_on", "until", "certificate_id"
CERT_SITES: Final = "certificate_sites"           # hidden: the Use on sites the card showed, checked again on Yes
BROWSER_APP: Final = "browser"                    # the one app open_app opens while a certificate is loaded
UNTIL_TEXT: Final = "the end of this task"
CARD_TITLE: Final = "Use your digital certificate on {host}?"
NO_CERT_TEXT: Final = ("There is no certificate in Vault: certificates for {host}. Ask the user to add one on Roost "
                       "on their Mac (Settings → Vault: certificates).")
OFF_FENCE_TEXT: Final = "Refused: {host} is not a site you may use in this task."
CERT_CHANGED_TEXT: Final = ("The page or the certificate changed since you asked, so I didn't install it. Look, "
                            "then call use_certificate again if the page still asks for it.")
CERT_FAILED_TEXT: Final = "Your computer couldn't take the certificate just now, so nothing was installed."
REOPEN_FAILED_TEXT: Final = ("Your certificate is installed, but the page didn't open again. Look, then call "
                             "use_certificate again if the page still asks for it.")
INSTALLED_TEXT: Final = ("Your certificate is installed for {sites}. The browser restarted and the page opened "
                         "again: look, then continue the sign-in (choose the certificate option on the page).")
BROWSER_ONLY_TEXT: Final = "Your digital certificate is loaded, so only the browser can be used until this task ends."
CERT_LINE: Final = "Using your certificate on {host} until this task ends"
_PAGE_FAILED = (DeskAsleep, DeskUnavailable, CdpClientError, UrlBlocked)

Notice = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class CertKit:
    """What a card's Yes needs to install (``ScreenReruns`` builds it): the keeper's certificate route, the chat
    line, and the work item the Yes continues (the install is removed once that task is done)."""

    keeper: CertKeeperLike
    notice: Notice | None = None
    continue_item: str | None = None


def _pick(certs: tuple[SavedCertificate, ...]) -> SavedCertificate:
    """The certificate used last, or else the first saved."""
    used = [cert for cert in certs if cert.last_used_at]
    return max(used, key=lambda cert: cert.last_used_at or "") if used else certs[0]


def _card(cert: SavedCertificate, url: str, host: str) -> PendingCall:
    """Every stored argument is shown or is one Yes checks (the certificate id, its Use on sites as a list)."""
    arguments = {CERT_ID: cert.id, CERT_SITES: list(cert.sites), CERT_ROW: f"{cert.label} · {cert.holder}",
                 SITE_ROW: host, ALLOWED_ROW: ", ".join(cert.sites), UNTIL_ROW: UNTIL_TEXT}
    labels = {CERT_ROW: "Certificate", SITE_ROW: "Site", ALLOWED_ROW: "Allowed on", UNTIL_ROW: "Until"}
    rows = tuple(ArgRow(key, label, str(arguments[key])) for key, label in labels.items())
    page = ActResolution(tool="click", url=url, host=host, target=None, point=None, covered_by="", nav_host="",
                         commit="account")
    return PendingCall(tool=CERT_TOOL, arguments=arguments, topic="browsing", title=CARD_TITLE.format(host=host),
                       floor="secret", rows=rows, act=resolution_to_json(page))


class CertUse:
    """Mixed into ``ComputerUse``: every attribute it reads is the runner's."""

    def _certs(self) -> VaultCertificateStore:
        return VaultCertificateStore(self._run.config)

    async def browser_only(self) -> bool:
        """A certificate is loaded in this bot's computer: no app but the browser, no window but Brave's."""
        return await self._certs().install_for(self._run.user_id, self._run.bot_id) is not None

    async def _use_certificate(self, args: CertificateIn, ctx: GateContext) -> CuOutcome:
        """The first call: the model's ``site`` (if any) is ignored; the page says where."""
        self._require_hands()
        host = normalise_host(host_of_url(await self._desk.page().url()))
        if self._fence is None or not host or not self._fence.allows(host):
            return CuOutcome(OFF_FENCE_TEXT.format(host=host or "this site"))
        certs = await self._certs().for_host(self._run.user_id, host)
        if not certs:
            return CuOutcome(NO_CERT_TEXT.format(host=host))
        if ctx.approval is None or not ctx.approval.cards:     # a handoff or room run parks no card
            return CuOutcome(NEEDS_YOUR_OK_TEXT)
        return CuOutcome("", parked=_card(_pick(certs), await self._desk.page().url(), host))

    async def cert_rerun(self, step: PendingCall, stored: ActResolution) -> StepOutcome:
        """Your Yes: your own Linux bot, the same site on the page, the certificate still serving it, then install."""
        kit: CertKit | None = getattr(self, "_cert", None)
        bot = await BotStore(self._run.config).get(self._run.user_id, self._run.bot_id)
        if kit is None or bot is None or bot.computer != _LINUX:
            return StepOutcome(False, CERT_FAILED_TEXT)
        url = await self._desk.page().url()
        host = normalise_host(host_of_url(url))
        site, cert_id = str(step.arguments.get(SITE_ROW, "")), str(step.arguments.get(CERT_ID, ""))
        if not host or host != site or host != normalise_host(stored.host):
            return StepOutcome(False, CERT_CHANGED_TEXT, tainted=True)
        try:
            bundle = await self._certs().bundle(self._run.user_id, cert_id)
        except CertificateNotFound:
            return StepOutcome(False, CERT_CHANGED_TEXT, tainted=True)
        if list(bundle.sites) != list(step.arguments.get(CERT_SITES) or ()):
            return StepOutcome(False, CERT_CHANGED_TEXT, tainted=True)    # not the Allowed on the card showed
        if not any(host_serves(allowed, host) for allowed in bundle.sites):
            return StepOutcome(False, CERT_CHANGED_TEXT, tainted=True)
        return await self._cert_install(kit, bundle, url, host)

    async def _cert_install(self, kit: CertKit, bundle: CertificateBundle, url: str, host: str) -> StepOutcome:
        """Record first (a crash still leaves a row the boot removes), then install; a failure drops the row."""
        user_id, bot_id = self._run.user_id, self._run.bot_id
        store = self._certs()
        try:
            p12, one_time = repack(bundle.bundle)
        except CertificateRefused:
            logger.warning("use_certificate for bot %s: the saved certificate did not re-pack", bot_id)
            return StepOutcome(False, CERT_FAILED_TEXT)
        await store.record_install(user_id, bot_id, bundle.id, kit.continue_item)
        try:
            await kit.keeper.install_certificate(bot_id, p12, one_time, bundle.sites, bundle.issuer, bundle.holder)
        except (DeskAsleep, DeskUnavailable) as exc:
            await store.drop_install(user_id, bot_id)
            logger.warning("use_certificate for bot %s: not installed: %s", bot_id, type(exc).__name__)
            return StepOutcome(False, CERT_FAILED_TEXT)
        if not await self._cert_reopen(url):
            return StepOutcome(False, REOPEN_FAILED_TEXT, tainted=True)
        await store.mark_used(user_id, bundle.id)
        await self._gate.record_approved(user_id, bot_id, CERT_AUDIT_ACTION,
                                         {"site": host, "certificate_id": bundle.id}, reason="approved", tainted=True)
        logger.info("use_certificate for bot %s on %s: installed", bot_id, host)
        if kit.notice is not None:
            await kit.notice(CERT_LINE.format(host=host))
        return StepOutcome(True, INSTALLED_TEXT.format(sites=", ".join(bundle.sites)), tainted=True)

    async def _cert_reopen(self, url: str) -> bool:
        """The keeper restarted the computer under the desk: the page call reconnects (its old connection is dead,
        ``roost/desk/page_keeping.py``), which starts a fresh Brave that reads the certificate, and opens the same
        page again."""
        try:
            await self._desk.open_page(url)
        except _PAGE_FAILED as exc:
            logger.warning("use_certificate for bot %s: the page did not open again: %s", self._run.bot_id,
                           type(exc).__name__)
            return False
        finally:
            self.state = loop.after_open(self.state)      # the page moved: the next act looks first
        return True
