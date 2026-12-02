"""Validated proactive-source and round settings, and the user's word on Atlas writing first; an
old config's retired keys still load."""

from datetime import time
from typing import Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

_RETIRED = {"check_seconds", "end_of_day_hour"}

# How much Atlas brings the user from work it started itself, the user's own choice: config.yaml's
# `bringing:` line, Balanced when it has none. It sets the bar a run of Atlas's own work is told
# and the number of notifications a day when the user gave none; nothing else.
type Bringing = Literal["quiet", "balanced", "eager"]
# The notifications a day each level allows when the user gave no number; Balanced keeps
# `proactivity.daily_notifications`, whose default is 10.
LEVEL_NOTIFICATIONS: dict[Bringing, int | None] = {"quiet": 3, "balanced": None, "eager": 20}


def level_of(value: object) -> Bringing | None:
    """`value` as a level, or None when it isn't one."""
    return next((level for level in LEVEL_NOTIFICATIONS if level == value), None)


class RoundSettings(BaseModel):
    """config.yaml's `proactivity.rounds:` keys: a round every `every_minutes` from
    `day_start_hour` until `day_end_hour` (24 for midnight) of the rep's own day."""

    model_config = ConfigDict(extra="forbid")
    every_minutes: int = Field(default=60, ge=5, le=1440)
    day_start_hour: int = Field(default=8, ge=0, le=23)
    day_end_hour: int = Field(default=20, ge=1, le=24)

    @model_validator(mode="after")
    def _a_day(self) -> Self:
        if self.day_end_hour <= self.day_start_hour:
            raise ValueError("proactivity.rounds.day_end_hour must come after day_start_hour.")
        return self


class ProactivitySettings(BaseModel):
    """config.yaml's `proactivity:` keys: `enabled` (false pauses source collection, proactive
    investigation and rounds, keeping receipts for resume), `catchup_days` a lost or new source
    position reads back, `daily_notifications` (the most notices a day for cards Atlas brought
    unasked; later ones arrive quietly) and `rounds`."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    catchup_days: int = Field(default=7, ge=1, le=30)
    daily_notifications: int = Field(default=10, ge=0, le=100)
    rounds: RoundSettings = Field(default_factory=RoundSettings)

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
        """Keys of what Atlas no longer does are passed over rather than refused, so an old
        config still loads: `check_seconds` set how often it checked apps (it checks none now),
        `end_of_day_hour` the hour of the 8pm pass (the day's last round does its job now)."""
        if isinstance(data, dict):
            given = cast(dict[str, object], data)
            return {key: value for key, value in given.items() if key not in _RETIRED}
        return data


class Hours(BaseModel):
    """The hours of the user's day, on their own clock, from `start` until `end`; an `end` before
    `start` runs past midnight."""

    model_config = ConfigDict(extra="forbid")
    start: time
    end: time

    @model_validator(mode="after")
    def _some_time(self) -> Self:
        if self.start == self.end:
            raise ValueError("The hours need a start and an end that differ, such as 09:00-18:00.")
        return self

    def hold(self, moment: time) -> bool:
        """Whether `moment` falls in these hours."""
        if self.start < self.end:
            return self.start <= moment < self.end
        return moment >= self.start or moment < self.end


class WritingFirst(BaseModel):
    """config.yaml's `writing_first:`, what the user told Atlas about it writing to them first
    (GLOSSARY: Writing first), saved by `SetWritingFirst`: the `hours` it may (none: any hour) and
    the most `notifications_a_day` (none: `proactivity.daily_notifications`). Outside the hours
    every notice Atlas raised without the user in the turn waits for them (`store.notifications`);
    rounds and Open item checks still run."""

    model_config = ConfigDict(extra="forbid")
    hours: Hours | None = None
    notifications_a_day: int | None = Field(default=None, ge=0, le=100)

    def allows(self, moment: time) -> bool:
        """Whether Atlas may write first at `moment` of the user's day."""
        return self.hours is None or self.hours.hold(moment)

    def saved(self) -> dict[str, object]:
        """As config.yaml keeps it and the tool shows it: times as HH:MM."""
        hours = self.hours
        return {
            "hours": {"start": f"{hours.start:%H:%M}", "end": f"{hours.end:%H:%M}"}
            if hours
            else None,
            "notifications_a_day": self.notifications_a_day,
        }
