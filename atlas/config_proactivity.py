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
    """config.yaml's `proactivity.rounds:` keys: a round every `every_minutes` around the clock
    (`0` to `24`) by default, or between `day_start_hour` and `day_end_hour` (24 for midnight) of
    the user's own day when explicitly configured."""

    model_config = ConfigDict(extra="forbid")
    every_minutes: int = Field(default=60, ge=5, le=1440)
    day_start_hour: int = Field(default=0, ge=0, le=23)
    day_end_hour: int = Field(default=24, ge=1, le=24)

    @model_validator(mode="after")
    def _a_day(self) -> Self:
        if self.day_end_hour <= self.day_start_hour:
            raise ValueError("proactivity.rounds.day_end_hour must come after day_start_hour.")
        return self


type CooldownScope = Literal["category", "global"]


class AttentionBudgetSettings(BaseModel):
    """config.yaml's `proactivity.attention:` keys: deterministic anti-annoyance brake for
    unsolicited offers.

    Always active when `enabled` is true: declined topics stay suppressed until reopened, and an
    ignored (`unanswered_after_hours`) or declined offer puts unsolicited offers into a quiet
    cooldown (`unanswered_cooldown_days`, `declined_cooldown_days`). By default
    (`cooldown_scope: category`), cooldowns throttle only the declined or unanswered category so
    urgent or unrelated categories stay unblocked. Setting `strict: true` (or explicitly setting
    `cooldown_scope: global` / `max_unsolicited_per_24h`) enforces global cooldowns, the rolling
    24-hour ceiling, and the fail-closed working-hours gate (falling back to `proactivity.rounds`
    hours when `writing_first.hours` is unset)."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    strict: bool = False
    cooldown_scope: CooldownScope = "category"
    max_unsolicited_per_24h: int = Field(default=1, ge=0, le=100)
    unanswered_cooldown_days: int = Field(default=2, ge=0, le=90)
    declined_cooldown_days: int = Field(default=2, ge=0, le=90)
    unanswered_after_hours: float = Field(default=24.0, gt=0.0, le=168.0)
    respect_working_hours: bool = True


class ProactivitySettings(BaseModel):
    """config.yaml's `proactivity:` keys: `enabled` (false pauses source collection, proactive
    investigation and rounds, keeping receipts for resume), `catchup_days` a lost or new source
    position reads back, `daily_notifications` (the most notices a day for cards Atlas brought
    unasked; later ones arrive quietly), `rounds`, and `attention`."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    catchup_days: int = Field(default=7, ge=1, le=30)
    daily_notifications: int = Field(default=10, ge=0, le=100)
    rounds: RoundSettings = Field(default_factory=RoundSettings)
    attention: AttentionBudgetSettings = Field(default_factory=AttentionBudgetSettings)

    @model_validator(mode="before")
    @classmethod
    def _retired(cls, data: object) -> object:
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
    """config.yaml's `writing_first:`, what the user told Atlas about it writing to them first,
    saved by `SetWritingFirst`: the `hours` it may (none: any hour) and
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
