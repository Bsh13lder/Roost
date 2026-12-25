"""GateChecks.route sends each guarded reason to exactly its own guard (fakes only, no model)."""

from __future__ import annotations

from typing import Any

import pytest

from roost.talk.gate_checks import GateChecks
from roost.talk.verdict import GateContext, Verdict

GUARDS = ("standing", "owner_words", "auto_review", "create_check", "routine_review")
REASON_TO_GUARD = {
    "standing_ok": "standing",
    "owner_words": "owner_words",
    "auto_review": "auto_review",
    "checked_create": "create_check",
    "routine_review": "routine_review",
}


class _FakeGuard:
    def __init__(self, label: str, calls: list[str]) -> None:
        self._label = label
        self._calls = calls

    async def confirm(self, *args: Any, **kwargs: Any) -> Verdict:
        self._calls.append(self._label)
        return Verdict("do", "allowed", text=self._label)


def _checks(calls: list[str]) -> GateChecks:
    checks = GateChecks(None)  # type: ignore[arg-type]  # the guards are all given: no config is read
    checks._standing = _FakeGuard("standing", calls)  # type: ignore[assignment]
    checks._owner_words = _FakeGuard("owner_words", calls)  # type: ignore[assignment]
    checks._auto_review = _FakeGuard("auto_review", calls)  # type: ignore[assignment]
    checks._create_check = _FakeGuard("create_check", calls)  # type: ignore[assignment]
    checks._routine_review = _FakeGuard("routine_review", calls)  # type: ignore[assignment]
    return checks


@pytest.mark.parametrize("reason", sorted(REASON_TO_GUARD))
async def test_gate_checks_route_reaches_each_guard(reason: str) -> None:
    calls: list[str] = []
    ctx = GateContext(allowed=frozenset({"tool"}))
    out = await _checks(calls).route("u1", Verdict("do", reason), "tool", {}, ctx)  # type: ignore[arg-type]
    assert calls == [REASON_TO_GUARD[reason]]
    assert out.text == REASON_TO_GUARD[reason]


async def test_gate_checks_route_passes_other_reasons_through() -> None:
    calls: list[str] = []
    verdict = Verdict("do", "allowed")
    out = await _checks(calls).route("u1", verdict, "tool", {}, GateContext(allowed=frozenset({"tool"})))
    assert out is verdict and calls == []
