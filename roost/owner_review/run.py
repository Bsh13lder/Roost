"""The tool runner's side of the owner-chat reviewer: run exactly the step the reviewer judged.

After a ``fits``, the step the Ask card would have shown (prepared by the handler, previewed and given its rows) runs
through ``DomainTools.execute``, the path a card's Yes takes, never ``run()`` with the model's raw arguments
(``install_app`` and ``connect_claude_code`` refuse ``run()`` anyway: ``ASK_ONLY``). It returns the whole
``ToolOutcome`` (not only its text), so whatever the step reads still taints the run."""

from __future__ import annotations

import json
import logging
from typing import Any, Mapping

from roost.approvals.models import PendingCall
from roost.owner_review.constants import OWNER_REVIEW_PER_RUN_MAX
from roost.talk.domain_tools import DomainTools, RecordContext
from roost.talk.outcome import ToolOutcome

logger = logging.getLogger(__name__)

DIDNT_RUN_TEXT = "It didn't run. Nothing changed."


def call_key(name: str, arguments: Mapping[str, Any]) -> str:
    """One call as a stable key: the same tool with the same arguments is the same call."""
    return json.dumps([name, arguments], sort_keys=True, default=str)


def may_review_again(reviewed: tuple[str, ...], key: str) -> bool:
    """A run gets at most ``OWNER_REVIEW_PER_RUN_MAX`` reviewed steps, and never the same call twice: after that the
    call shows its card (the reviewer judges each call alone, so a looping run must meet the owner)."""
    return len(reviewed) < OWNER_REVIEW_PER_RUN_MAX and key not in reviewed


async def run_reviewed(domain: DomainTools, step: PendingCall, ctx: RecordContext) -> ToolOutcome:
    """``domain.execute(step.tool, dict(step.arguments), ctx)``: exactly what the card's Yes would run. An error is
    a plain "didn't run" (only its type is logged: a step's text or a file's path never reaches a log)."""
    if not domain.handles(step.tool):
        return ToolOutcome(DIDNT_RUN_TEXT, failed=True)
    try:
        return await domain.execute(step.tool, dict(step.arguments), ctx)
    except Exception as exc:
        logger.warning("A reviewed %s step of bot %s failed: %s", step.tool, ctx.bot_id, type(exc).__name__)
        return ToolOutcome(DIDNT_RUN_TEXT, failed=True)
