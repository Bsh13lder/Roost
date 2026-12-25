"""Owner, 2026-12-01 (Gela waited ~100 s with no trace of where): a model step or a tool call slower than
``SLOW_STEP_WARN_S`` leaves one warning in the gateway log with the tool's name and the seconds only, never the
request, a result, page text or anything typed."""

from __future__ import annotations

import logging

from roost.llm.types import ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.talk import steps
from roost.talk.steps import step_loop

_REQUEST = ModelRequest(system="", turns=(), tools=(), model="m")
_SECRET_WORDS = "my private words"


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Scripted:
    def __init__(self, clock: _Clock, steps_, model_s: float) -> None:
        self._steps, self._clock, self._model_s = list(steps_), clock, model_s

    async def stream(self, request):
        self._clock.now += self._model_s
        for event in self._steps.pop(0):
            yield event


class _Runner:
    block = None
    parked = None

    def __init__(self, clock: _Clock, tool_s: float) -> None:
        self._clock, self._tool_s = clock, tool_s

    async def run(self, call):
        self._clock.now += self._tool_s
        return _SECRET_WORDS


async def _run(monkeypatch, *, model_s: float, tool_s: float) -> None:
    clock = _Clock()
    monkeypatch.setattr(steps.time, "monotonic", clock)

    async def on_delta(text):
        return None

    script = [[TextDelta(_SECRET_WORDS), ToolCallRequested(id="c1", name="look", arguments={"q": _SECRET_WORDS}),
               TurnDone("tool_use")], [TextDelta("Done."), TurnDone("end_turn")]]
    await step_loop(model=_Scripted(clock, script, model_s), request_for=lambda added: _REQUEST,
                    tool_runner=_Runner(clock, tool_s), max_steps=8, deadline_s=10_000, on_delta=on_delta)


async def test_a_slow_model_step_and_a_slow_tool_each_leave_one_warning(monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger="roost.talk.steps")
    await _run(monkeypatch, model_s=steps.SLOW_STEP_WARN_S + 5, tool_s=steps.SLOW_STEP_WARN_S + 1)
    lines = [r.getMessage() for r in caplog.records]
    assert any("model step" in line and "took" in line for line in lines)
    assert any("tool look took" in line for line in lines)
    assert _SECRET_WORDS not in caplog.text


async def test_quick_steps_leave_no_warning(monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger="roost.talk.steps")
    await _run(monkeypatch, model_s=1, tool_s=1)
    assert caplog.records == []
