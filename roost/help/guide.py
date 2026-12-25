"""roost_help: the user guide's best sections for a question, by word overlap.

The guide is Roost's own text (never a page or a file of the user's), so reading it taints nothing. The tool reads
that one file and nothing else."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from roost.constants import ROOST_HELP_MAX_CHARS, ROOST_HELP_QUESTION_MAX_CHARS, ROOST_HELP_SECTIONS_MAX
from roost.llm.types import ToolSpec
from roost.talk.tool_def import ToolDef

ROOST_HELP: Final = "roost_help"
# /app/docs in the gateway image, the repo's docs/ everywhere else (the package sits one level under both).
GUIDE_PATH: Final = Path(__file__).resolve().parents[2] / "docs" / "user-guide.md"
BAD_HELP_TEXT: Final = "Refused: roost_help needs a question in a few words."
NO_GUIDE_TEXT: Final = "The user guide is not available here."
CONTENTS_LEAD: Final = "I found nothing on that. The guide's sections are:"
_STOP: Final = frozenset({
    "the", "and", "for", "how", "can", "does", "what", "with", "that", "this", "you", "your", "are", "from", "into",
    "roost", "bot", "its", "not", "has", "have", "who", "why", "when", "where", "which", "they", "them", "their",
})
_WORD: Final = re.compile(r"[a-z0-9]{3,}")
_HEADING_WEIGHT: Final = 3

ROOST_HELP_SPEC = ToolSpec(
    name=ROOST_HELP,
    description=("Ask how Roost itself works: its screens, Settings, the Board, the Vault, Take control, the phone app, "
                 "Private names. You get the best matching parts of Roost's user guide. It reads nothing else."),
    input_schema={
        "type": "object",
        "properties": {"question": {"type": "string", "minLength": 1, "maxLength": ROOST_HELP_QUESTION_MAX_CHARS,
                                    "description": "What you want to know, in a few words."}},
        "required": ["question"],
    },
)
ROOST_HELP_TOOL_DEFS: tuple[ToolDef, ...] = (ToolDef(ROOST_HELP_SPEC, "read"),)


class HelpArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question: str = Field(min_length=1, max_length=ROOST_HELP_QUESTION_MAX_CHARS)


def _words(text: str) -> frozenset[str]:
    """Lower-case words of three letters or more, a trailing s folded, the common ones dropped."""
    found = (word.rstrip("s") if len(word) > 3 else word for word in _WORD.findall(text.lower()))
    return frozenset(word for word in found if word not in _STOP)


def split_sections(markdown: str) -> tuple[tuple[str, str], ...]:
    """The guide's ``## `` sections as (heading, whole section text), in order; text before the first is dropped."""
    sections: list[tuple[str, list[str]]] = []
    for line in markdown.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), [line]))
        elif sections:
            sections[-1][1].append(line)
    return tuple((heading, "\n".join(lines).strip()) for heading, lines in sections)


@lru_cache(maxsize=1)
def _guide_sections() -> tuple[tuple[str, str], ...]:
    try:
        return split_sections(GUIDE_PATH.read_text(encoding="utf-8"))
    except OSError:
        return ()


def _score(question: frozenset[str], heading: str, body: str) -> int:
    return (_HEADING_WEIGHT * len(question & _words(heading))) + len(question & _words(body))


def answer_from(sections: tuple[tuple[str, str], ...], question: str) -> str:
    """The best sections (at most ``ROOST_HELP_SECTIONS_MAX``, best first) cut to ``ROOST_HELP_MAX_CHARS``;
    with no word in common, the guide's contents list."""
    if not sections:
        return NO_GUIDE_TEXT
    asked = _words(question)
    scored = sorted(((_score(asked, h, b), -i, h, b) for i, (h, b) in enumerate(sections)), reverse=True)
    best = [(h, b) for score, _, h, b in scored[:ROOST_HELP_SECTIONS_MAX] if score > 0]
    if not best:
        return "\n".join((CONTENTS_LEAD, *(f"- {heading}" for heading, _ in sections)))[:ROOST_HELP_MAX_CHARS]
    return "\n\n".join(body for _, body in best)[:ROOST_HELP_MAX_CHARS]


def roost_help(arguments: Mapping[str, Any]) -> str:
    """The tool's result: the guide's best sections for ``question``, or the refusal sentence the model reads."""
    try:
        args = HelpArgs.model_validate(dict(arguments))
    except ValidationError:
        return BAD_HELP_TEXT
    return answer_from(_guide_sections(), args.question)
