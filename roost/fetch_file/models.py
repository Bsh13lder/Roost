"""fetch_file's arguments at the boundary (pydantic): what the model asks for, and the step a card stores."""

from __future__ import annotations

from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

from roost.constants import CHAT_FILE_NAME_MAX_CHARS, FETCH_TEXT_URL_MAX

NAME_ARG_MAX_CHARS = 400   # a longer name is cut to CHAT_FILE_NAME_MAX_CHARS anyway; past this it is refused


class FetchArgs(BaseModel):
    """The model's call: the file's link and, if it likes, a name."""
    model_config = ConfigDict(extra="ignore", frozen=True)

    url: StrictStr = Field(max_length=FETCH_TEXT_URL_MAX)
    name: StrictStr | None = Field(None, max_length=NAME_ARG_MAX_CHARS)


class StoredFetch(BaseModel):
    """The card's stored step: the checked link, the name the file gets and the link's site, all shown as rows."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: StrictStr = Field(min_length=1, max_length=FETCH_TEXT_URL_MAX)
    name: StrictStr = Field(min_length=1, max_length=CHAT_FILE_NAME_MAX_CHARS)
    site: StrictStr = Field(min_length=1)


def parse_args(arguments: Mapping[str, Any]) -> FetchArgs | None:
    try:
        return FetchArgs.model_validate(dict(arguments))
    except ValidationError:
        return None


def parse_stored(arguments: Mapping[str, Any]) -> StoredFetch | None:
    try:
        return StoredFetch.model_validate(dict(arguments))
    except ValidationError:
        return None
