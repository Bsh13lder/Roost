"""``SendCheckGuard``: what the gate does with a ``send_check`` verdict before the click or key runs.

The pure judge only saw that, in your own chat, a send, submit or accept would send text the bot wrote. The guard
reads your chat and the boxes (through the runner's ``SendSource``) and asks the bot's own model. A "no", nothing
of yours to judge by, a missing source or an error is the Send card with the fixed key ``send_unsure``: the check
can only add a card, never let more through than before."""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Awaitable, Callable

from roost.llm.registry import check_model
from roost.llm.types import Model
from roost.send_check.check import SendFacts, send_fits
from roost.send_check.constants import SEND_CHECK_SWITCH, WHY_SEND_UNSURE
from roost.standing.guard import floor_ask
from roost.talk.owner_chat import OWNER_CHAT_ACT_REASON
from roost.talk.verdict import GateContext, Verdict

SendSource = Callable[[], Awaitable[SendFacts]]


def unsure(ctx: GateContext) -> Verdict:
    return replace(floor_ask(ctx), why=WHY_SEND_UNSURE)


def send_check_on() -> bool:
    return os.environ.get(SEND_CHECK_SWITCH, "").strip().lower() != "off"


class SendCheckGuard:
    def __init__(self, worker: Model) -> None:
        self._worker = worker

    async def confirm(self, verdict: Verdict, ctx: GateContext, source: SendSource | None) -> Verdict:
        if not send_check_on():
            return replace(verdict, reason=OWNER_CHAT_ACT_REASON)     # switched off: as before, audited so
        if source is None:
            return unsure(ctx)
        facts = await source()
        if not facts.has_your_words() or not facts.drafts:
            return unsure(ctx)
        fits = await send_fits(self._worker, facts, model_id=check_model(ctx.check_model), privacy=ctx.privacy)
        return verdict if fits else unsure(ctx)
