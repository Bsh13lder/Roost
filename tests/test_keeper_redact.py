"""A Claude key never leaves the keeper in a workspace's output (docs/plans/2026-11-18-roost-technician.md, Task 2)."""

from __future__ import annotations

from roost.keeper.redact import redact_secrets


def test_a_claude_key_is_hidden():
    assert redact_secrets("token sk-ant-oat01-AbCdEf123456") == "token [a Claude key, hidden]"


def test_every_key_in_the_text_is_hidden():
    text = "a sk-ant-api03-xyz_ABC-1234 b sk-ant-oat01-QQQQQQQQ\n"
    assert redact_secrets(text) == "a [a Claude key, hidden] b [a Claude key, hidden]\n"


def test_text_without_a_key_is_unchanged():
    for text in ("", "hello", "sk-ant-short", "the sk-ant- prefix alone"):
        assert redact_secrets(text) == text


def test_a_key_cut_before_its_prefix_is_still_hidden():
    for cut in ("oat01-AbCdEf123456", "api03-xyz_ABC-1234", "ort01-QQQQQQQQ", "admin01-AbCdEf123456"):
        assert redact_secrets(f"…{cut} done") == "…[a Claude key, hidden] done"
