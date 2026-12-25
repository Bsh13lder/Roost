"""Secrets hidden from a workspace's output (docs/plans/2026-11-18-roost-technician.md, Task 2).

Claude Code's credentials live in the Technician box's ``/claude``, which the bot's own user cannot read; if a key
reaches a command's output or a job's log anyway, the keeper hides it here before anything goes to the gateway."""

from __future__ import annotations

import re

# A whole key, or one whose ``sk-ant-`` was cut off (a job log's tail can start mid-key).
_CLAUDE_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}|(?:api|oat|ort|admin)\d{2}-[A-Za-z0-9_\-]{8,}")
_HIDDEN = "[a Claude key, hidden]"


def redact_secrets(text: str) -> str:
    return _CLAUDE_KEY.sub(_HIDDEN, text)
