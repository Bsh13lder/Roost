"""Privacy P2 (owner, 2026-11-14, "continue in that order"): a look sends a picture of a web page only when the
bot asks for one. The numbered controls and the page text are enough to act; a picture is for images and layout.
Another app in front still always sends its picture (runner_desktop), since it has no text summary."""

from __future__ import annotations

from roost.computer_use.models import LookIn
from roost.computer_use.tool_specs import LOOK_SPEC


def test_a_look_is_text_only_unless_the_bot_asks_for_the_picture():
    assert LookIn().picture is False
    assert LookIn(picture=True).picture is True


def test_the_look_tool_tells_the_model_the_picture_is_on_request():
    picture = LOOK_SPEC.input_schema["properties"]["picture"]["description"]
    assert "Default false" in picture
    assert "picture=true" in LOOK_SPEC.description
    assert "unless picture is false" not in LOOK_SPEC.description
