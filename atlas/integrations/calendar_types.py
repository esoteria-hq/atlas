"""Calendars as Atlas handles them from any provider: an event as read, busy times, what a new or
changed event says, and a meeting as reading takes it into the Rolodex."""

from dataclasses import dataclass, field
from datetime import datetime, time


@dataclass(frozen=True)
class Attendee:
    email: str
    # accepted, declined, tentative or needsAction.
    response: str
    # Their name as the calendar gives it; "" when it gives none.
    name: str = ""


@dataclass(frozen=True)
class CalendarEvent:
    event_id: str
    calendar_id: str
    title: str
    # Aware datetimes; an all-day event's run from midnight UTC of its first day to that of the
    # day after its last.
    start: datetime
    end: datetime
    all_day: bool
    location: str
    description: str
    meeting_link: str
    organizer: str
    attendees: list[Attendee]
    # The rep's own answer: accepted (always, on an event they organize), declined, tentative or
    # needsAction (unanswered, or invited only through a group).
    response: str
    # Where it opens in its calendar app, as the provider gives it; "" when it gives none.
    link: str = ""
    # The IANA zone its times were set in, else its calendar's, by current name; "" when the
    # provider names neither (or names a zone tzdata doesn't know).
    zone: str = ""


@dataclass(frozen=True)
class EventListing:
    """The events a window holds, soonest first; `cut` when a calendar had more in it than one
    listing takes; `problems` names each calendar of the account that failed, in plain words,
    while the others answered."""

    events: list[CalendarEvent]
    cut: bool
    problems: list[str] = field(default_factory=list[str])
    # The IANA zone the account's primary calendar is set to; "" when the provider doesn't say.
    zone: str = ""


@dataclass(frozen=True)
class BusyTimes:
    """Who is busy when over a window: the rep, across their own calendars (None when none of them
    could say); each guest (None for one the rep can't see, or whose calendar failed for any part
    of the window, so it is never taken as free); and `problems`, naming in plain words each of
    the rep's calendars whose busy times the provider couldn't give."""

    mine: list[tuple[datetime, datetime]] | None
    guests: dict[str, list[tuple[datetime, datetime]] | None]
    problems: list[str] = field(default_factory=list[str])
    # The IANA zone the user's primary calendar is set to; "" when the provider doesn't say.
    zone: str = ""
    # The user's working hours as their calendar keeps them; None when it gives none (Google's
    # API has none).
    working_hours: "WorkingHours | None" = None


@dataclass(frozen=True)
class WorkingHours:
    """The days and hours someone works, as their calendar keeps them, on the clock of `zone`."""

    # Weekdays, Monday 0 to Sunday 6.
    days: frozenset[int]
    start: time
    end: time
    # IANA, by current name.
    zone: str


@dataclass(frozen=True)
class EventFields:
    """What a new or changed event says; a field left None isn't changed."""

    title: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    attendees: list[str] | None = None
    location: str | None = None
    description: str | None = None
    add_meet: bool = False


@dataclass(frozen=True)
class CalendarMeeting:
    """One meeting on a calendar as reading takes it into the Rolodex: an event, or one
    occurrence of a repeating event, with who was invited and their answers; or word that it was
    cancelled, when only its id is known."""

    # The calendar's id for this one occurrence (Google's instance id, Graph's occurrence id),
    # which stays the same when it moves.
    meeting_id: str
    # Unix seconds it starts.
    start: float
    title: str
    organizer: Attendee | None
    # Everyone invited, the organizer among them or not; rooms and other resources left out.
    attendees: tuple[Attendee, ...]
    cancelled: bool = False
    # Its iCalendar UID as the provider gives it (Google's iCalUID, one for a whole repeating
    # event; Graph's iCalUId, one per occurrence), and, for an occurrence of a repeating event,
    # the start it was first given (Unix seconds); "" and None when the provider gives none.
    ical_uid: str = ""
    original_start: float | None = None


@dataclass(frozen=True)
class CalendarChanges:
    """One page of the meetings changed on a calendar since a changed-since marker."""

    meetings: list[CalendarMeeting]
    # Where the next page starts; None after the last.
    cursor: str | None
    # The marker to read changes since next time, given by the last page (None on the others).
    marker: str | None
