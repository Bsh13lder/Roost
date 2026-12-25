"""Markdown or HTML as one line of plain words, for the chat list's previews
(owner, 2026-11-17: never ``**`` marks or HTML bits). The phone's
notifications use the same rules (``mobile/lib/notify/plain_text.dart``)."""

from __future__ import annotations

import re

# A block-level tag ends a line; any other tag just goes.
_BLOCK_TAG = re.compile(r"<\s*(br|/?p|/?div|/?li|/?h[1-6]|/?tr|/?ul|/?ol|/?blockquote)\b[^>]*>", re.IGNORECASE)
_ANY_TAG = re.compile(r"<!--[\s\S]*?-->|</?[a-zA-Z][^>]*>")

# One pass, so a written "&amp;lt;" comes back as "&lt;", never "<" (never ``html.unescape``).
_ENTITIES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&#x27;": "'", "&nbsp;": " "}
_ENTITY = re.compile("|".join(re.escape(entity) for entity in _ENTITIES))

_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_WIKILINK = re.compile(r"\[\[([^\]|]*)(?:\|([^\]]*))?\]\]")

# Line marks: a fence, a rule, a table's rule row, a heading, quotes, a bullet, a task box.
_FENCE = re.compile(r"^\s*(```|~~~).*$")
_RULE = re.compile(r"^\s*([-*_]\s*){3,}$")
_TABLE_RULE = re.compile(r"^\s*\|?(\s*:?-{3,}:?\s*\|)+(\s*:?-{3,}:?\s*)?$")
_LINE_LEAD = re.compile(r"^\s*((>\s?)+|#{1,6}\s+)*(([-*+]|\d+[.)])\s+)?(\[[ xX]\]\s+)?")
_CELL_WALL = re.compile(r"\s*\|\s*")

# Paired marks with words inside; "2 * 3" and snake_case stay as they are.
_STRONG = re.compile(r"(\*\*|~~)(\S(?:.*?\S)?)\1")
_STRONG_UNDER = re.compile(r"(^|[^\w])__(\S(?:.*?\S)?)__(?!\w)")
_EMPHASIS = re.compile(r"(^|[\s(\[])[*_]([^*_\s](?:[^*_]*[^*_\s])?)[*_](?=[\s).,!?:;\]]|$)")
_CODE = re.compile(r"`+([^`]*)`+")
_STRAY_STRONG = re.compile(r"(^|\s)\*\*(?=\S)|(?<=\S)\*\*(?=\s|$)")
_SPACE = re.compile(r"\s+")

# A backslash-escaped mark ("\\*", "\\[") is the mark itself: it hides as a
# private-use character while the marks are read, then comes back.
_ESCAPABLE = "\\`*_{}[]()#+-.!>|~<"
_HIDE_BASE = 0xE000
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!>|~<])")
_HIDDEN = re.compile(f"[{chr(_HIDE_BASE)}-{chr(_HIDE_BASE + len(_ESCAPABLE) - 1)}]")


def _hide(text: str) -> str:
    return _ESCAPED.sub(lambda m: chr(_HIDE_BASE + _ESCAPABLE.index(m.group(1))), text)


def _unhide(text: str) -> str:
    return _HIDDEN.sub(lambda m: _ESCAPABLE[ord(m.group(0)) - _HIDE_BASE], text)


def _wikilink_words(match: re.Match[str]) -> str:
    label = match.group(2)
    return label if label and label.strip() else match.group(1)


def _clean_line(line: str) -> str:
    if _FENCE.match(line) or _RULE.match(line) or _TABLE_RULE.match(line):
        return ""
    words = _CELL_WALL.sub(" ", _LINE_LEAD.sub("", line, count=1))
    words = _CODE.sub(r"\1", words)
    words = _STRONG.sub(r"\2", words)
    words = _STRONG_UNDER.sub(r"\1\2", words)
    words = _EMPHASIS.sub(r"\1\2", words)
    words = _STRAY_STRONG.sub(lambda m: m.group(1) or "", words)
    words = _unhide(_ENTITY.sub(lambda m: _ENTITIES[m.group(0)], words))
    return _SPACE.sub(" ", words).strip()


def plain_text(text: str) -> str:
    """``text`` (markdown or HTML) as one line of plain words."""
    flat = _ANY_TAG.sub("", _BLOCK_TAG.sub("\n", _hide(text)))
    flat = _LINK.sub(r"\1", _WIKILINK.sub(_wikilink_words, _IMAGE.sub(r"\1", flat)))
    lines = (_clean_line(line) for line in flat.split("\n"))
    return " ".join(line for line in lines if line)
