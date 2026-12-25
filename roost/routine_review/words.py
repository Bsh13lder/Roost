"""Roost's own words for what you allowed a routine to do (never a bot's text)."""

from __future__ import annotations

from roost.approvals.preview import call_phrase
from roost.computer_use.fence import site_of
from roost.routine_review.constants import ACT_TOOL_PREFIX

ALLOWANCE_PREFIX = "Allowed by you: "


def allowance_words(tool: str) -> str:
    """The consent line the reviewer reads for an allowed tool, e.g. "Allowed by you: delete a task"."""
    return ALLOWANCE_PREFIX + call_phrase(tool).lower()


ACT_ACTION_WORDS = {
    "send": "send",
    "post": "post",
    "submit": "submit a form",
    "accept": "accept",
}


def act_allowance_words(action: str, host: str) -> str:
    """The consent line for an allowed act on one site, e.g. "Allowed by you: send on upwork.com" (the host as its
    site, ``www.`` dropped, as the fence reads it). ``ValueError`` for an action Roost has no words for, or no host."""
    site = site_of(host)
    if action not in ACT_ACTION_WORDS or not site:
        raise ValueError("An act allowance needs a known action and a host.")
    return f"{ALLOWANCE_PREFIX}{ACT_ACTION_WORDS[action]} on {site}"


def words_for(tool: str, host: str | None) -> str:
    """Roost's words for an allowance key: an act's ("act:send" with its host) or a record tool's (no host)."""
    if tool.startswith(ACT_TOOL_PREFIX):
        return act_allowance_words(tool.removeprefix(ACT_TOOL_PREFIX), host or "")
    if host is not None:
        raise ValueError("A record allowance has no host.")
    return allowance_words(tool)
