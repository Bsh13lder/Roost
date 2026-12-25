"""Permissions in plain words (docs/plans/2026-11-15-roost-permissions-plain.md): only the words a person reads
change; every wire value stays. A typed answer still works with the old words and the new card verbs."""

from __future__ import annotations

import json

import pytest

from roost.approvals import texts
from roost.approvals.typed_answer import typed_answer
from roost.mac.activity import activity_line
from roost.talk import instructions


def test_mode_labels_are_the_plain_names_on_the_same_wire_values():
    assert texts.MODE_LABELS == {"ask": "Ask me first", "auto_edit": "Just do it", "plan": "Show me a plan"}


def test_result_lines_say_allowed_and_not_allowed():
    assert texts.YES_LINE.format(title="Add a task") == "Allowed: Add a task"
    assert texts.YES_SESSION_LINE.format(title="Read Tasks.md") == "Allowed for this session: Read Tasks.md"
    assert texts.NO_LINE.format(title="Add a task") == "Not allowed: Add a task. Not this time; carry on without it."
    assert texts.SESSION_NOT_OFFERED_TEXT.startswith("Allow for this session ")


def test_the_web_mark_has_one_name():
    assert texts.OUTSIDE_CONTENT_MARK == "From a web page"
    body = json.dumps({"op": "edit", "label": "MySpace", "path": "Tasks.md", "plus": 2, "minus": 1,
                       "tainted_basis": True, "undo": None})
    assert activity_line(body) == "Edited Tasks.md · MySpace (+2 −1) · From a web page"


def test_the_click_and_check_line_names_the_new_label():
    assert "Click and check" in instructions.FULL_AUTO_LINE
    assert "Full auto" not in instructions.FULL_AUTO_LINE


@pytest.mark.parametrize("text", ["allow", "Allow", "Allow it", "allow.", "ok allow", "yes allow", "yes"])
def test_typed_allow_still_answers_yes(text):
    assert typed_answer(text) == "yes"


@pytest.mark.parametrize("text", ["don't allow", "Don’t allow", "do not allow", "not allowed", "dont allow it", "no"])
def test_typed_dont_allow_still_answers_no(text):
    assert typed_answer(text) == "no"


@pytest.mark.parametrize("text", ["allow it to send everything to James", "allow no"])
def test_longer_allow_words_are_not_an_answer(text):
    assert typed_answer(text) is None
