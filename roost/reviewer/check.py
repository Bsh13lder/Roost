"""One bounded, tool-less worker call for a model check, and the exact-word test of its reply."""

from __future__ import annotations

from roost.llm.types import Model, PrivacyScope
from roost.memory.worker import ask_worker
from roost.reviewer.models import ReviewFacts, ReviewResult, ReviewSpec
from roost.reviewer.render import render


async def answer(worker: Model, spec: ReviewSpec, facts: ReviewFacts, *, model_id: str,
                 privacy: PrivacyScope | None = None) -> ReviewResult:
    """Ask ``worker`` on ``model_id``. Any failure is ``ReviewResult(None, <exception type name>)``; never logs.
    ``privacy`` names the user whose listed names the privacy pass hides from the check."""
    try:
        reply = await ask_worker(worker, agent=spec.agent, system=spec.system, text=render(facts),
                                 model_id=model_id, timeout_s=spec.timeout_s, images=facts.images,
                                 privacy=privacy)
    except Exception as exc:      # the caller decides what a failure means; its text is never kept
        return ReviewResult(None, type(exc).__name__)
    return ReviewResult(reply.strip().casefold(), None)


def passes(spec: ReviewSpec, result: ReviewResult) -> bool:
    return result.reply == spec.yes
