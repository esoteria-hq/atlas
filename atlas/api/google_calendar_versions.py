"""What a Google Calendar change is, as a person would see it. An event's version is made from
what a person sees (its time, title, people and their replies, place, notes, link), never from
what Google rewrites when nothing changed (etag, updated). An occurrence of a repeating meeting
that keeps its usual time is the series' change, made without its date, so every such occurrence
shares one version and a change to the series wakes Atlas once (live 2026-10-25: Google touching
one daily series made 730 Wake-ups, twice). An occurrence moved, or cancelled alone, is its own."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast

type Json = dict[str, Any]

# What a person sees of an event, as Google lists it.
_SEEN = (
    "summary",
    "description",
    "location",
    "status",
    "start",
    "end",
    "recurrence",
    "hangoutLink",
    "eventType",
)


@dataclass(frozen=True)
class CalendarChange:
    """The event a change is about (the occurrence's id, or its series' for a series change),
    what its version is made from, and what the Wake-up's context says of the series (empty for an
    event of its own)."""

    calendar: str
    event: str
    seen: Json
    context: Json = field(default_factory=dict[str, Any])

    @property
    def resource(self) -> str:
        return self.calendar + "/" + self.event


def change(calendar: str, item: str, current: Json, *, series_cancelled: bool) -> CalendarChange:
    """The change `current` (google_current.snapshot's read of `item`) is. `series_cancelled`:
    the occurrence's whole series is cancelled, which is one change, not one per occurrence."""
    event = cast(Json, current.get("current_resource") or {})
    series = event.get("recurringEventId")
    if not isinstance(series, str) or not series or not _keeps_its_place(event, series_cancelled):
        return CalendarChange(calendar, item, _seen(event) | _absence(current))
    seen = _seen(event)
    for end in ("start", "end"):
        if end in seen:
            seen[end] = _time_of_day(cast(Json, seen[end]))
    return CalendarChange(
        calendar,
        series,
        seen,
        {
            "repeating_meeting": {"series_id": series, "occurrence_shown": item},
            "meaning": (
                "A change to a repeating meeting: it applies to every occurrence that keeps its "
                "usual time, and current_resource is one of them."
            ),
        },
    )


def _keeps_its_place(event: Json, series_cancelled: bool) -> bool:
    """Whether the occurrence is as its series has it: neither moved nor cancelled alone."""
    if event.get("status") == "cancelled":
        return series_cancelled
    original = cast(Json, event.get("originalStartTime") or {})
    start = cast(Json, event.get("start") or {})
    if "date" in original or "date" in start:
        return original.get("date") == start.get("date")
    return _instant(original.get("dateTime")) == _instant(start.get("dateTime"))


def _instant(written: object) -> datetime | None:
    if not isinstance(written, str):
        return None
    return datetime.fromisoformat(written.replace("Z", "+00:00"))


def _time_of_day(moment: Json) -> Json:
    """A start or end without its date: an occurrence's time of day in its time zone."""
    written = moment.get("dateTime")
    if not isinstance(written, str):
        return {"all_day": True}
    return {"time": written[11:19], "timeZone": moment.get("timeZone")}


def _seen(event: Json) -> Json:
    seen: Json = {key: event[key] for key in _SEEN if key in event}
    seen["attendees"] = sorted(
        (
            {
                key: guest.get(key)
                for key in ("email", "responseStatus", "optional", "comment", "resource")
            }
            for guest in cast(list[Json], event.get("attendees") or [])
        ),
        key=lambda guest: str(guest["email"]),
    )
    seen["organizer"] = cast(Json, event.get("organizer") or {}).get("email")
    conference = cast(Json, event.get("conferenceData") or {})
    seen["conference"] = sorted(
        str(entry.get("uri")) for entry in cast(list[Json], conference.get("entryPoints") or [])
    )
    seen["attachments"] = sorted(
        str(attached.get("fileUrl"))
        for attached in cast(list[Json], event.get("attachments") or [])
    )
    return seen


def _absence(current: Json) -> Json:
    """An event Google no longer has is a change of its own."""
    return {"absent": True} if current.get("source_absent") else {}
