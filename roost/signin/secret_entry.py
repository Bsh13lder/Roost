"""``SecretEntry``: your password or code, typed into the box on the bot's own computer (B3, owner decision
2026-10-23; ``docs/plans/2026-10-23-roost-tabs-signin-flow.md``).

``type_secret`` checks the card (yours, open, a field card, a Linux bot, you not holding the computer), takes the
computer's screen lease, reads the page again (the card's host; the focused secret box, or else the one visible
secret box, clicked first), sends the value as one ``type`` through the keeper's input route (text on stdin only),
and presses nothing else. Then the audit gets the kind and the length, and the card closes as cleared with your
line "I typed your <kind> into the box. Carry on." (the bot clicks Next or Sign in itself). No Vault row is saved
here: the sign-in is not finished yet, and a login is saved only once the computer looks signed in (A1). With Save in
Vault (owner, 2026-11-08) a password (never a code) is also kept sealed in Vault: passwords for the card's site, with
the user name the page's own sign-in box holds (empty when there is none).

The value lives only in this call's arguments: it is never logged, stored, published, put in a message, an audit
row or a prompt. Errors are logged by type name only."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from roost.computer_use.models import PageTarget
from roost.computer_use.session import ComputerUseLease
from roost.desk import DeskAsleep, DeskUnavailable, InputRefusedByComputer, ScreenInput
from roost.desk.cdp import CdpClientError
from roost.desk.control import ControlLock
from roost.desk.page_geometry import viewport_to_screen
from roost.desk.stuck import host_of_url
from roost.desk.ready import wait_ready
from roost.desk.tabs import bring_up_site_tab, open_in_new_tab
from roost.desk.url_policy import check_url
from roost.signin.keep_box import NONE as NO_KEEP_BOX, set_keep_box
from roost.signin.secret_texts import (
    BUSY_DETAIL, HELD_DETAIL, MANY_BOXES_DETAIL, NO_BOX_DETAIL, NO_NAME_BOX_DETAIL, NOT_TYPED_DETAIL,
    WRONG_PAGE_DETAIL, typed_line,
)
from roost.stuck.models import CardClosed, CardState, StuckCard
from roost.stuck.service import StuckService
from roost.stuck.store import StuckStore
from roost.constants import SIGN_IN_REOPEN_READY_S, VAULT_USERNAME_MAX_CHARS
from roost.vault.models import normalise_host
from roost.vault.passwords import NewLogin, PasswordsFull, VaultPasswordStore

logger = logging.getLogger(__name__)

SECRET_AUDIT_ACTION = "secret_typed"
_PASSWORD = "password"
NOT_SAVED_LINE = "It wasn't saved in Vault: passwords (it is full); delete an old login in Settings."
_LINUX = "linux"
_NOT_TYPED = (DeskAsleep, DeskUnavailable, InputRefusedByComputer, CdpClientError, ValueError)


def _sign_in_secret(target: PageTarget) -> bool:
    """A password or code box; never a card box (those only the Pay card fills)."""
    return target.secret_field and not target.card_field


async def _sign_in_name(page: Any) -> str:
    """What the page's one email or user name box holds; empty when there is none, or more than one."""
    boxes = [target for target in await page.targets() if target.sign_in_box and not target.secret_field]
    if len(boxes) != 1:
        return ""
    return ((await page.box_text(boxes[0].node_id)) or "").strip()[:VAULT_USERNAME_MAX_CHARS]


class NotFieldCard(Exception):
    """The card shows no masked field (or its bot is not on Linux): the route answers 400."""


class NoNameField(Exception):
    """A name was sent to a card that shows no email or user-name box: the route answers 400."""


def _name_box(target: PageTarget) -> bool:
    """The page's email or user-name sign-in box (owner, 2026-12-01): never a secret, card or other site's box."""
    return target.sign_in_box and not target.secret_field and not target.card_field and not target.cross_origin_frame


class FieldRefused(Exception):
    """Nothing was typed, and ``detail`` says why in plain words: the route answers 409 and the card stays open."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class SecretEntry:
    def __init__(self, stuck: StuckStore, service: StuckService, bots: Any, desks: Any, control: ControlLock,
                 leases: ComputerUseLease, gate: Any, *, vault: VaultPasswordStore | None = None) -> None:
        self._stuck = stuck
        self._service = service
        self._bots = bots
        self._desks = desks
        self._control = control
        self._leases = leases
        self._gate = gate
        self._vault = vault

    async def type_secret(self, user_id: str, card_id: str, value: str, *, save: bool = False,
                          name: str = "", keep: bool | None = None) -> StuckCard | None:
        """``None``: not your card. ``CardClosed``, ``NotFieldCard``, ``NoNameField`` or ``FieldRefused`` otherwise.
        ``name`` (owner, 2026-12-01) goes into the page's one email or user-name box first; empty leaves it as is.
        ``keep`` (owner, 2026-12-03) ticks or unticks the page's own Keep me signed in box; None leaves it."""
        card = await self._stuck.get(user_id, card_id)
        if card is None:
            return None
        if card.state is not CardState.OPEN:
            raise CardClosed(card_id)
        bot = await self._bots.get(user_id, card.bot_id)
        if not card.secret_field or bot is None or bot.computer != _LINUX:
            raise NotFieldCard(card_id)
        if name and not card.name_field:
            raise NoNameField(card_id)
        if self._control.held(bot.id) is not None:
            raise FieldRefused(HELD_DETAIL)
        username, box = await self._type_with_lease(card, value, name, keep)
        saved = await self._save(user_id, card, username, value) if save else True
        detail = {"kind": card.secret_field, "length": len(value), **({"name_length": len(name)} if name else {}),
                  **({"keep": keep, "keep_box": box} if keep is not None else {})}
        await self._gate.record_approved(user_id, bot.id, SECRET_AUDIT_ACTION, detail,
                                         reason="approved", tainted=card.tainted)
        typed = typed_line(card.secret_field, keep, box)
        line = typed if saved else f"{typed} {NOT_SAVED_LINE}"
        return await self._service.clear(user_id, card_id, "try_again", keep=None, line=line)

    async def _save(self, user_id: str, card: StuckCard, username: str, value: str) -> bool:
        """Save in Vault, after the typing: a password only (never a code). A save that fails never undoes the
        typing or leaves the card open (security review L4); it is logged by type name only."""
        if card.secret_field != _PASSWORD or self._vault is None:
            return True
        try:
            await self._vault.save(user_id, NewLogin(host=normalise_host(card.host), username=username,
                                                     password=value))
        except (PasswordsFull, ValueError) as exc:
            logger.warning("A password for card %s was typed but not saved: %s", card.id, type(exc).__name__)
            return False
        return True

    async def _type_with_lease(self, card: StuckCard, value: str, name: str, keep: bool | None) -> tuple[str, str]:
        """Types the value; returns what the page's sign-in box holds (the user name to save with it) and what the
        page's Keep me signed in box did."""
        lease = f"secret:{card.id}"
        if not self._leases.acquire(card.bot_id, lease):
            raise FieldRefused(BUSY_DETAIL)
        try:
            desk = self._desks.for_bot(card.bot_id, _LINUX)
            username = await self._type(card, desk, value, name)
            return username, await _keep_box(desk, keep)
        except _NOT_TYPED as exc:
            logger.warning("A secret for card %s of bot %s was not typed: %s", card.id, card.bot_id,
                           type(exc).__name__)
            raise FieldRefused(NOT_TYPED_DETAIL) from None
        finally:
            self._leases.release(card.bot_id, lease)

    async def _type(self, card: StuckCard, desk: Any, value: str, name: str) -> str:
        page = await _card_tab_in_front(desk, card)
        if page is None:
            raise FieldRefused(NOT_TYPED_DETAIL)
        geo = await page.geometry()                   # the bot's tab in front, its window up
        box, focused = await self._box(page, card)
        if name:                                      # checked before anything is typed: all or nothing
            await _type_name(page, desk, await _the_name_box(page), name, geo)
            focused = False
        username = name or await _sign_in_name(page)
        if not focused:
            x, y = viewport_to_screen(box.box.center(), geo)
            await desk.send_input(ScreenInput("move", x, y, window=geo.window_rect))
            await desk.send_input(ScreenInput("click", x, y, window=geo.window_rect))
            now = await page.focused()
            if now is None or now.node_id != box.node_id or not _sign_in_secret(now):
                raise FieldRefused(NOT_TYPED_DETAIL)
        await desk.send_input(ScreenInput("type", text=value, window=geo.window_rect))
        return username

    @staticmethod
    async def _box(page: Any, card: StuckCard) -> tuple[PageTarget, bool]:
        """The secret box to type into and whether it already has focus, or ``FieldRefused``."""
        if host_of_url(await page.url()).lower() != card.host.lower():
            raise FieldRefused(WRONG_PAGE_DETAIL.format(host=card.host))
        focused = await page.focused()
        if focused is not None and _sign_in_secret(focused) and not focused.cross_origin_frame:   # review L5
            return focused, True
        boxes = [target for target in await page.targets() if _sign_in_secret(target)]
        if not boxes:
            raise FieldRefused(NO_BOX_DETAIL)
        if len(boxes) > 1:
            raise FieldRefused(MANY_BOXES_DETAIL)
        return boxes[0], False


async def _keep_box(desk: Any, keep: bool | None) -> str:
    """The page's own Keep me signed in box, after the typing: a box that won't play never undoes what was typed."""
    page = desk.page()
    if keep is None or page is None:
        return NO_KEEP_BOX
    try:
        return await set_keep_box(page, desk, keep)
    except _NOT_TYPED as exc:
        logger.info("a keep-me-signed-in box was left as it was: %s", type(exc).__name__)
        return NO_KEEP_BOX


async def _card_tab_in_front(desk: Any, card: StuckCard) -> Any:
    """The page to type into. Owner, 2026-12-01: a routine may have brought another tab to the front while the card
    waited; the bot's tab on the card's site comes back first (its own tab first). 2026-12-02: with none (a page
    watch had loaded WhatsApp over it), the card's own page on its site opens in a new tab and settles; ``_box`` then
    finds the box or refuses as before."""
    page = desk.page()
    if page is None or host_of_url(await page.url()).lower() == card.host.lower():
        return page
    if not await bring_up_site_tab(desk, card.host) and card.url \
            and host_of_url(card.url).lower() == card.host.lower():
        await open_in_new_tab(desk, check_url(card.url))
        await _settle(desk.page())
    return desk.page()


async def _settle(page: Any) -> None:
    """A reopened sign-in page gets ``SIGN_IN_REOPEN_READY_S`` to settle; one that never does is checked anyway."""
    if page is None:
        return
    try:
        await wait_ready(page, SIGN_IN_REOPEN_READY_S, clock=time.monotonic, sleep=asyncio.sleep)
    except Exception as exc:     # the box check that follows decides
        logger.info("a reopened sign-in page did not settle: %s", type(exc).__name__)


async def _the_name_box(page: Any) -> PageTarget:
    boxes = [target for target in await page.targets() if _name_box(target)]
    if len(boxes) != 1:
        raise FieldRefused(NO_NAME_BOX_DETAIL if not boxes else MANY_BOXES_DETAIL)
    return boxes[0]


async def _type_name(page: Any, desk: Any, box: PageTarget, name: str, geo: Any) -> None:
    """Your email or user name into the page's own box, replacing what it held, then read back."""
    if ((await page.box_text(box.node_id)) or "").strip() == name:
        return
    x, y = viewport_to_screen(box.box.center(), geo)
    await desk.send_input(ScreenInput("move", x, y, window=geo.window_rect))
    await desk.send_input(ScreenInput("click", x, y, window=geo.window_rect))
    now = await page.focused()
    if now is None or now.node_id != box.node_id or not await page.select_box(box.node_id):
        raise FieldRefused(NOT_TYPED_DETAIL)
    await desk.send_input(ScreenInput("type", text=name, window=geo.window_rect))
    if ((await page.box_text(box.node_id)) or "").strip() != name:
        raise FieldRefused(NOT_TYPED_DETAIL)
