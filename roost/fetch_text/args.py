"""fetch_text's arguments, validated at the boundary (pydantic): the address, where to read on, what to find."""

from __future__ import annotations

from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from roost.constants import CU_READ_FIND_MAX, FETCH_TEXT_URL_MAX

BAD_FETCH_ARGS_TEXT = "Refused: fetch_text needs a web address (url), and start (0 or more) or find words."


class FetchTextArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str = Field(min_length=1, max_length=FETCH_TEXT_URL_MAX)
    start: int = Field(0, ge=0)
    find: str | None = Field(None, min_length=1, max_length=CU_READ_FIND_MAX)

    @field_validator("url")
    @classmethod
    def _trimmed(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("an empty address")
        return trimmed


def parse_fetch_args(arguments: Mapping[str, Any]) -> FetchTextArgs | str:
    """The call's arguments, or the refusal sentence the model reads."""
    try:
        return FetchTextArgs.model_validate(dict(arguments))
    except ValidationError:
        return BAD_FETCH_ARGS_TEXT
