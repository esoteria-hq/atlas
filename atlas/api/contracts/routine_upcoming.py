"""What runs in the user's next days (routine.upcoming)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RoutineUpcomingParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(
        default=7, ge=1, le=14, description="How many of the user's days, today first."
    )


# A run of the user's own routine, Atlas's morning brief, or its brief before one meeting.
type UpcomingRunKind = Literal["routine", "morning", "pre_meeting"]


class UpcomingMeeting(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str


class UpcomingRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: float = Field(
        description="Unix seconds: a scheduled routine's time, a brief's time to be written."
    )
    routine_id: str
    name: str = Field(description="The routine's name, as Routines lists it.")
    kind: UpcomingRunKind
    meeting: UpcomingMeeting | None = Field(
        default=None,
        description="The meeting a pre-meeting brief is for; null for every other run.",
    )


class UpcomingDay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: str = Field(description="The user's local date, YYYY-MM-DD.")
    runs: list[UpcomingRun]
    more_of: list[str] = Field(
        default_factory=list[str],
        description=(
            "The routines that run more often that day than `runs` lists "
            "(`routine_upcoming.RUNS_A_DAY`), by id: their first runs are listed, the rest left "
            "out."
        ),
    )


class RoutineUpcomingResult(BaseModel):
    """What runs in the user's next days, earliest first, by the day it falls on in `timezone`:
    each scheduled or one-off routine that is on, each morning brief, and each pre-meeting brief at
    the time the brief loop writes it. A day with nothing to run is left out, and so is a routine
    an app's event starts, which has no time until that event comes."""

    model_config = ConfigDict(extra="forbid")
    timezone: str
    days: list[UpcomingDay]
    calendar_unread: bool = Field(
        default=False,
        description=(
            "Pre-meeting briefs are on and the selected calendar couldn't be read, so none are "
            "listed."
        ),
    )
