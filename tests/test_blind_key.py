"""A Space, Delete or Backspace with nothing Roost can name in focus (owner, 2026-12-24: Gela's card "Press Space ·
On (no words on it)" on a Google Docs page). Nobody can judge that card, so there is none: the bot is told to aim."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from PIL import Image

from roost.computer_use.models import PressKeyIn
from roost.computer_use.resolve import resolve_key
from roost.computer_use.texts import BLIND_KEY_TEXT
from roost.desk.fake_cu import fake_target

URL = "https://docs.google.com/document/d/1/edit"


def _page(target):
    async def focused():
        return target

    async def targets():
        return ()

    async def screenshot():
        shot = io.BytesIO()
        Image.new("RGB", (200, 200)).save(shot, "JPEG")
        return shot.getvalue()
    return SimpleNamespace(focused=focused, targets=targets, screenshot=screenshot)


async def _refusal(key: str, target=None) -> str:
    return (await resolve_key(_page(target), PressKeyIn(key=key, expect="the doc changes"), URL)).refusal


@pytest.mark.parametrize("key", ["Space", "Delete", "Backspace"])
async def test_a_key_into_nothing_is_told_to_aim_not_a_card(key):
    assert await _refusal(key) == BLIND_KEY_TEXT


@pytest.mark.parametrize("key", ["Enter", "Escape", "Tab", "PageDown"])
async def test_other_keys_are_as_before(key):
    assert await _refusal(key) == ""


@pytest.mark.parametrize("key", ["Space", "Delete"])
async def test_a_control_with_no_words_at_all_is_no_card_either(key):
    assert await _refusal(key, fake_target("other", "", 10, 10)) == BLIND_KEY_TEXT
