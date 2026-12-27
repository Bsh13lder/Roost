"""``AgreedGuard``: what the gate does with an ``agreed_work`` verdict before a routine's instructions are saved.

The pure judge only saw that, in your own chat after outside content, a bot writes instructions for later work. The
guard reads your chat and asks the bot's own model. A "no", no source or an error saves nothing: the bot is told to
use its proposal card, where your Approve saves it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from roost.agreed.check import AgreedFacts, agreed_fits
from roost.agreed.constants import AGREED_UNSURE_REASON, AGREED_UNSURE_TEXT
from roost.llm.registry import check_model
from roost.llm.types import Model
from roost.talk.verdict import GateContext, Verdict

AgreedSource = Callable[[], Awaitable[AgreedFacts]]


def unsure() -> Verdict:
    return Verdict("never", AGREED_UNSURE_REASON, AGREED_UNSURE_TEXT)


class AgreedGuard:
    def __init__(self, worker: Model) -> None:
        self._worker = worker

    async def confirm(self, verdict: Verdict, ctx: GateContext, source: AgreedSource | None) -> Verdict:
        if source is None:
            return unsure()
        fits = await agreed_fits(self._worker, await source(), model_id=check_model(ctx.check_model),
                                 privacy=ctx.privacy)
        return verdict if fits else unsure()
