"""A file's name as Roost keeps it: no path marks or control characters, cut to ``CHAT_FILE_NAME_MAX_CHARS``.

Shared by the upload route and ``fetch_file`` (a name a bot gives, or a link's last part)."""

from __future__ import annotations

import re

from roost.constants import CHAT_FILE_NAME_MAX_CHARS

FALLBACK_NAME = "file"
_BAD_NAME_CHARS = re.compile(r"[/\\\x00-\x1f\x7f]")


def clean_name(raw: str | None) -> str:
    """The name without path marks or control characters, cut to ``CHAT_FILE_NAME_MAX_CHARS``; ``file`` when
    nothing is left."""
    name = _BAD_NAME_CHARS.sub("", raw or "").strip()[:CHAT_FILE_NAME_MAX_CHARS].strip()
    return name or FALLBACK_NAME
