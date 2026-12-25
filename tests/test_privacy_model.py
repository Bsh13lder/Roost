"""The privacy pass: every model call goes through PrivateModel, so the model never reads an email, phone
number, IBAN, card or ID number, while the person and the tools still get the real values."""

from __future__ import annotations

import pytest

from roost.config import load_config
from roost.llm.registry import make_model, make_worker_model
from roost.llm.types import ChatTurn, ImagePart, ModelRequest, TextDelta, ToolCallRequested, TurnDone
from roost.privacy.model import PrivateModel

EMAIL = "ana@gmail.com"
IBAN = "ES91 2100 0418 4502 0005 1332"


class Recorder:
    def __init__(self, events):
        self.events = events
        self.requests: list[ModelRequest] = []

    async def stream(self, request):
        self.requests.append(request)
        for event in self.events:
            yield event


def request() -> ModelRequest:
    return ModelRequest(
        system=f"What I remember: the owner's email is {EMAIL}.",
        turns=(ChatTurn("user", f"pay my rent to {IBAN}"), ChatTurn("tool", f"page: {EMAIL}", "t1", "read_text")),
        tools=(), model="m", images=(ImagePart("image/jpeg", b"jpg"),),
    )


async def collect(model, req):
    return [event async for event in model.stream(req)]


async def test_the_model_reads_placeholders_and_the_caller_gets_real_values():
    inner = Recorder([TextDelta("Paying ⟦iban"), TextDelta(" 1⟧ for ⟦email 1⟧."),
                      ToolCallRequested("c1", "type", {"text": "⟦email 1⟧"}), TurnDone("end_turn")])
    events = await collect(PrivateModel(inner), request())
    sent = inner.requests[0]
    every_text = sent.system + "".join(turn.text for turn in sent.turns)
    assert EMAIL not in every_text and IBAN not in every_text
    assert "⟦email 1⟧" in sent.system and "⟦iban 1⟧" in sent.turns[0].text
    assert sent.turns[1].tool_call_id == "t1" and sent.images == request().images
    text = "".join(event.text for event in events if isinstance(event, TextDelta))
    assert text == f"Paying {IBAN} for {EMAIL}."
    calls = [event for event in events if isinstance(event, ToolCallRequested)]
    assert calls == [ToolCallRequested("c1", "type", {"text": EMAIL})]
    assert isinstance(events[-1], TurnDone)


async def test_held_text_comes_out_before_a_tool_call_and_at_the_end():
    inner = Recorder([TextDelta("half ⟦"), ToolCallRequested("c1", "look", {}), TextDelta("tail ⟦"),
                      TurnDone("end_turn")])
    events = await collect(PrivateModel(inner), request())
    assert [type(e).__name__ for e in events] == ["TextDelta", "TextDelta", "ToolCallRequested", "TextDelta",
                                                  "TextDelta", "TurnDone"]
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "half ⟦tail ⟦"


async def test_a_request_with_nothing_private_goes_out_unchanged():
    plain = ModelRequest(system="hi", turns=(ChatTurn("user", "plan my week"),), tools=(), model="m")
    inner = Recorder([TurnDone("end_turn")])
    await collect(PrivateModel(inner), plain)
    assert inner.requests == [plain]


async def test_held_text_still_comes_out_when_the_model_fails_mid_answer():
    class Failing(Recorder):
        async def stream(self, request):
            self.requests.append(request)
            yield TextDelta("ok ⟦pho")
            raise RuntimeError("cut")

    seen: list[str] = []
    with pytest.raises(RuntimeError, match="cut"):
        async for event in PrivateModel(Failing([])).stream(request()):
            seen.append(event.text)
    assert "".join(seen) == "ok ⟦pho"


@pytest.fixture
def env(tmp_path):
    return {"ROOST_DATA_DIR": str(tmp_path / "data"), "ROOST_DESKS_DIR": str(tmp_path / "desks"),
            "ROOST_MODEL": "scripted"}


def test_both_factories_hide_by_default_and_roost_privacy_off_turns_it_off(env):
    on = load_config(env)
    assert on.privacy == "on"
    assert isinstance(make_model(on), PrivateModel) and isinstance(make_worker_model(on), PrivateModel)
    off = load_config({**env, "ROOST_PRIVACY": "off"})
    assert not isinstance(make_model(off), PrivateModel)
    assert not isinstance(make_worker_model(off), PrivateModel)
    with pytest.raises(ValueError, match="ROOST_PRIVACY"):
        load_config({**env, "ROOST_PRIVACY": "maybe"})
