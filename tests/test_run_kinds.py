"""``routine_run``: a routine run is exactly a run whose approval state carries a ``StandingState``."""

from __future__ import annotations

from dataclasses import dataclass

from roost.standing.models import StandingState
from roost.talk.run_kinds import routine_run
from roost.talk.verdict import GateContext


@dataclass(frozen=True)
class _State:
    standing: StandingState | None


def test_routine_run_is_true_only_with_a_standing_state():
    ctx = GateContext(allowed=frozenset())
    assert not routine_run(ctx)
    assert not routine_run(GateContext(allowed=frozenset(), approval=_State(None)))   # type: ignore[arg-type]
    empty = StandingState("r", "do it", (), "2026-11-24")   # no permissions still counts
    assert routine_run(GateContext(allowed=frozenset(), approval=_State(empty)))   # type: ignore[arg-type]
