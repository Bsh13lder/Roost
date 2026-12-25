"""The reviewer's data: what a check is told, how it is asked and what came back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from roost.llm.types import ImagePart


@dataclass(frozen=True)
class Consent:
    """What the owner said or approved: one tag, one or more parts, each capped from its head or its tail."""
    tag: str                       # "instructions" | "owner_words" | "owner_request"
    parts: tuple[str, ...]         # one part: <tag>text</tag>; several: <tag>\n<message>…</message>\n</tag>
    limit: int
    keep: Literal["head", "tail"] = "head"
    part_tag: str = "message"
    nested: bool = False           # True: always the multi-line form (the create check), even for one part


@dataclass(frozen=True)
class Field:
    tag: str
    text: str
    limit: int


@dataclass(frozen=True)
class ReviewFacts:
    consent: Consent
    fields: tuple[Field, ...]
    images: tuple[ImagePart, ...] = ()
    extra: tuple[str, ...] = ()    # lines the caller built and escaped itself, after the fields (the routine reviewer)


@dataclass(frozen=True)
class ReviewSpec:
    agent: str
    system: str
    yes: str                       # "fits" | "safe"
    timeout_s: float


@dataclass(frozen=True)
class ReviewResult:
    reply: str | None              # the stripped, casefolded reply; None on any failure
    failure: str | None            # the exception's type name, for the caller's own log line
