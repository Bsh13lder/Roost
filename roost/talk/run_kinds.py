"""What kind of run a gate context belongs to. A routine run always carries a ``StandingState`` (even with no
permissions), so ``standing is None`` means "not a routine run" and nothing else. ``GateContext.chain`` marks a
handoff or room run."""

from __future__ import annotations

from roost.talk.verdict import GateContext


def routine_run(ctx: GateContext) -> bool:
    """True for a routine's own run."""
    return ctx.approval is not None and ctx.approval.standing is not None


def chain_run(ctx: GateContext) -> bool:
    """True for a handoff or room run (step 5), never a routine's own run or a run of your own chat."""
    return ctx.chain and not routine_run(ctx) and not ctx.owner_chat
