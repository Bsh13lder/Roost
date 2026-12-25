"""The chat feel's prompt rules (owner, 2026-12-19): a bot never shows the user its tool names or code words."""

from __future__ import annotations

from roost.talk.chat_feel import NO_TOOL_NAMES_RULE, chat_feel_section


def test_chat_feel_has_no_tool_names_rule():
    assert NO_TOOL_NAMES_RULE == ("Never show the user your tool names or code words (like mac_save_file); say what "
                                  "you can do in plain words.")
    assert NO_TOOL_NAMES_RULE in chat_feel_section()
