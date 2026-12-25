"""The body every offline sync sends (docs/plans/2026-11-08-roost-offline-tasks.md O4, Offline 2): the phone's own
``client_id``, the line as typed and the moment it was typed. Shared by ``POST /api/tasks/offline`` and
``POST /api/money/offline`` so both refuse exactly the same bodies."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import ClassVar
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from roost.constants import OFFLINE_CLOCK_SKEW_S, OFFLINE_TYPED_AT_MAX_AGE_DAYS, QUICK_LINE_MAX_LENGTH
from roost.timezones import local_tz

TYPED_AT_TEXT = "That time is not one the phone could have typed the line at."


class OfflineLineIn(BaseModel):
    """A line kept offline. ``typed_at`` is not more than ``OFFLINE_TYPED_AT_MAX_AGE_DAYS`` old nor later than now
    by more than ``OFFLINE_CLOCK_SKEW_S``; a subclass names its own words for an empty line."""

    model_config = ConfigDict(extra="forbid")
    EMPTY_TEXT: ClassVar[str] = "Type a few words."
    client_id: UUID
    text: str = Field(min_length=1, max_length=QUICK_LINE_MAX_LENGTH)
    typed_at: AwareDatetime

    @field_validator("text")
    @classmethod
    def _has_words(cls, value: str) -> str:
        if not value.strip():
            raise ValueError(cls.EMPTY_TEXT)
        return value

    @field_validator("typed_at")
    @classmethod
    def _plausible(cls, value: datetime) -> datetime:
        now = datetime.now(local_tz())
        if value > now + timedelta(seconds=OFFLINE_CLOCK_SKEW_S) or value < now - timedelta(
                days=OFFLINE_TYPED_AT_MAX_AGE_DAYS):
            raise ValueError(TYPED_AT_TEXT)
        return value

    def local_typed_at(self) -> datetime:
        return self.typed_at.astimezone(local_tz())
