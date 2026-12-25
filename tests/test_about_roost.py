"""Private names, task 8: every bot's instructions say what Roost is and what ⟦…⟧ means."""

from __future__ import annotations

from roost.bots.models import Avatar, Bot, BotStatus
from roost.talk.instructions import _ABOUT_ROOST_TEXT, build_instructions, routine_section
from roost.rooms.models import RoomContext

_BOT = Bot(
    id="bot-1", user_id="user-1", name="Scout", job="read the news", instructions="",
    avatar=Avatar("round", "#22c55e", "none"), template_id=None, status=BotStatus.RESTING, model_override=None,
    created_at="2026-10-13T00:00:00+00:00", updated_at="2026-10-13T00:00:00+00:00", computer="mac_brave",
)

_EXACT = (
    "You are a bot in Roost, a private assistant that runs on the user's own Mac; their records stay there, "
    "encrypted at rest. Text in ⟦…⟧ with a kind and a number inside (person and 1, or email and 2) is a real private value Roost hid from you "
    "on purpose: write it exactly as it is, never guess or ask what it stands for, and Roost shows the user the "
    "real value. Copy it with the same ⟦ ⟧ brackets. For how Roost itself works (its screens, Settings, the phone app, the Vault), call roost_help."
)


def test_the_text_is_exact():
    assert _ABOUT_ROOST_TEXT == _EXACT


def test_it_is_in_an_own_chat_prompt():
    assert _EXACT in build_instructions(_BOT)


def test_it_is_in_a_routine_run_prompt():
    prompt = build_instructions(_BOT, routine=routine_section("Daily", "08:00"))
    assert _EXACT in prompt


def test_it_is_in_a_room_prompt():
    room = RoomContext(room_id="r1", name="Team", members=(), coordinator_id=None)
    assert _EXACT in build_instructions(_BOT, room=room)
