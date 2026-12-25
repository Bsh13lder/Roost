"""``ScreenReruns``: a card's approved screen act, run outside any run (``ApprovedCalls``).

Kept apart from ``roost/computer_use/runner.py`` (the loop itself) so that file stays small."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Literal

from roost.approvals.models import PendingCall, StepOutcome
from roost.computer_use import session as loop
from roost.computer_use.cert_use import CertKit
from roost.computer_use.runner import LINUX, NO_SCREEN_TEXT, ComputerUse, CuRun
from roost.config import Config
from roost.desk.control import ControlLock
from roost.events.hub import EventHub
from roost.lessons.signals import LessonSignals
from roost.purchases.run_line import post_card_purchase
from roost.talk.notices import post_notice
from roost.vault.cert_keeper import CertKeeperLike


def card_signal_key(card_id: str) -> str:
    """The run id an approved card's re-run works (and records its lesson signals) under."""
    return f"card:{card_id}"


async def _quiet(_: str) -> None:
    """An approved re-run has no live run to announce in: the card's result line says what happened."""


class ScreenReruns:
    """Runs a card's approved act outside any run (``ApprovedCalls``): the bot's own Linux computer, its own
    lease (``card:<id>``), this chat's fence, and the same re-resolve before the click."""

    def __init__(self, config: Config, bots: Any, desks: Any, gate: Any, events: EventHub,
                 leases: loop.ComputerUseLease, control: ControlLock | None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 signals: LessonSignals | None = None, *, talk: Any = None,
                 cert_keeper: CertKeeperLike | None = None) -> None:
        self._config = config
        self._bots = bots
        self._desks = desks
        self._gate = gate
        self._events = events
        self._leases = leases
        self._control = control
        self._sleep = sleep
        self._signals = signals
        self._talk = talk                  # None: the certificate's chat line is not posted
        self._cert_keeper = cert_keeper    # None: a certificate card's Yes installs nothing

    async def rerun(self, user_id: str, card: Any, step: PendingCall, *,
                    reason: Literal["approved", "skip_done"] = "approved") -> StepOutcome:
        bot = await self._bots.get(user_id, card.bot_id)
        if bot is None or bot.computer != LINUX:
            return StepOutcome(False, NO_SCREEN_TEXT)
        computer = ComputerUse(
            CuRun(self._config, user_id, bot.id, card.thread_id, card_signal_key(card.id)),
            desk=self._desks.for_bot(bot.id, bot.computer), gate=self._gate, events=self._events,
            leases=self._leases, control=self._control, announce=_quiet, sleep=self._sleep,
            signals=self._signals, cert=self._cert_kit(user_id, card),
        )
        outcome = await computer.rerun(step, reason=reason)
        if outcome.ok and reason == "approved":       # a Purchase card's click went out: never a silent purchase
            await post_card_purchase(self._config, self._events, user_id, card, talk=self._talk)
        return outcome

    def _cert_kit(self, user_id: str, card: Any) -> CertKit | None:
        """Vault: certificates: the keeper, the chat line under the card, and the item the Yes continues (its
        ``answer_item_id``: the install is removed once that task is done)."""
        if self._cert_keeper is None:
            return None
        talk, events = self._talk, self._events

        async def notice(line: str) -> None:
            if talk is not None:
                await post_notice(talk, events, user_id, card.thread_id, line)
        return CertKit(keeper=self._cert_keeper, notice=notice, continue_item=card.answer_item_id)
