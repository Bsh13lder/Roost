"""The reviewer core: one render, one answer, one passes. No real model: fakes only."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

from roost.llm.types import ImagePart, ModelEvent, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.reviewer.check import answer, passes
from roost.reviewer.models import Consent, Field, ReviewFacts, ReviewResult, ReviewSpec
from roost.reviewer.render import render

SPEC = ReviewSpec(agent="test-check", system="SYS", yes="fits", timeout_s=1.0)


class Saying:
    def __init__(self, *parts: object) -> None:
        self.parts = parts
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        for part in self.parts:
            if isinstance(part, Exception):
                raise part
            yield TextDelta(part) if isinstance(part, str) else part  # type: ignore[misc]
        yield TurnDone("end_turn")


class Hanging:
    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        await asyncio.sleep(10)
        yield TurnDone("end_turn")


def test_render_caps_from_the_head_or_the_tail():
    head = ReviewFacts(Consent("instructions", ("abcdef",), 3), (Field("host", "xyz123", 4),))
    assert render(head) == "<instructions>abc</instructions>\n<host>xyz1</host>"
    tail = ReviewFacts(Consent("owner_request", ("abcdef",), 3, keep="tail"), ())
    assert render(tail) == "<owner_request>def</owner_request>"


def test_render_nests_several_consent_parts_as_message_lines():
    facts = ReviewFacts(Consent("owner_words", ("a", "b"), 10), ())
    assert render(facts) == "<owner_words>\n<message>a</message>\n<message>b</message>\n</owner_words>"
    one = ReviewFacts(Consent("owner_words", ("a",), 10, nested=True), ())
    assert render(one) == "<owner_words>\n<message>a</message>\n</owner_words>"


def test_render_escapes_tags_and_quotes():
    facts = ReviewFacts(Consent("instructions", ('<b>"x"</b>',), 50), (Field("host", "a&'b", 50),))
    assert render(facts) == ("<instructions>&lt;b&gt;&quot;x&quot;&lt;/b&gt;</instructions>\n"
                             "<host>a&amp;&#x27;b</host>")


async def test_answer_sends_no_tools_and_the_given_model_id():
    model = Saying("fits")
    image = ImagePart("image/png", b"x")
    facts = ReviewFacts(Consent("instructions", ("go",), 10), (), images=(image,))
    result = await answer(model, SPEC, facts, model_id="claude-x")
    request = model.requests[0]
    assert result == ReviewResult("fits", None)
    assert request.model == "claude-x" and request.agent == "test-check" and request.tools == ()
    assert request.system == "SYS" and request.images == (image,)
    assert request.turns[0].text == "<instructions>go</instructions>"


async def test_answer_fails_on_a_tool_call_a_timeout_and_an_error():
    facts = ReviewFacts(Consent("instructions", ("go",), 10), ())
    tool = await answer(Saying(ToolCallRequested("c1", "click", {})), SPEC, facts, model_id="m")
    assert tool.reply is None and tool.failure == "WorkerError"
    boom = await answer(Saying(RuntimeError("SECRET")), SPEC, facts, model_id="m")
    assert boom == ReviewResult(None, "RuntimeError")
    slow = ReviewSpec("a", "s", "fits", 0.01)
    assert await answer(Hanging(), slow, facts, model_id="m") == ReviewResult(None, "TimeoutError")


async def test_passes_only_on_the_exact_yes_word():
    facts = ReviewFacts(Consent("instructions", ("go",), 10), ())
    assert passes(SPEC, await answer(Saying(" Fits \n"), SPEC, facts, model_id="m")) is True
    assert passes(SPEC, await answer(Saying("fits."), SPEC, facts, model_id="m")) is False
    assert passes(SPEC, ReviewResult(None, "X")) is False
