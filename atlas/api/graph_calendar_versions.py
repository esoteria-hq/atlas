"""What an Outlook calendar change is, as a person would see it, as `google_calendar_versions` is
for Google: an event's version is made from what a person sees (its time, subject, people and
their replies, place, notes, link), never what Graph rewrites with nothing changed (changeKey,
lastModifiedDateTime, its etag), and an occurrence of a series Graph lists as `occurrence` (one
not moved or changed alone, which Graph calls an `exception`) is its series' change, made without
its date, so a change to the series wakes Atlas once."""

from dataclasses import dataclass, field
from typing import Any, cast

type Json = dict[str, Any]


@dataclass(frozen=True)
class CalendarChange:
    """The Graph resource a change is about (the event's, or its series master's), what its
    version is made from, and what the Wake-up's context says of the series (empty for an event
    of its own)."""

    resource: str
    seen: Json
    context: Json = field(default_factory=dict[str, Any])


def change(resource: str, context: Json) -> CalendarChange:
    """The change `context` (graph_current.snapshot's read of `resource`) is."""
    event = cast(Json, context.get("current_event") or {})
    if context.get("source_deleted"):
        return CalendarChange(resource, {"deleted": True})
    seen = _seen(event)
    series = event.get("seriesMasterId")
    if event.get("type") != "occurrence" or not isinstance(series, str) or not series:
        return CalendarChange(resource, seen)
    for end in ("start", "end"):
        moment = cast(Json, seen.get(end) or {})
        seen[end] = {
            "time": str(moment.get("dateTime", ""))[11:19],
            "timeZone": moment.get("timeZone"),
        }
    return CalendarChange(
        resource.rsplit("/", 1)[0] + "/" + series,
        seen,
        {
            "repeating_meeting": {"series_id": series, "occurrence_shown": resource},
            "meaning": (
                "A change to a repeating meeting: it applies to every occurrence that keeps its "
                "usual time, and the occurrence read is one of them."
            ),
        },
    )


def _seen(event: Json) -> Json:
    def address(person: object) -> object:
        return cast(Json, cast(Json, person or {}).get("emailAddress") or {}).get("address")

    return {
        "subject": event.get("subject"),
        "body": cast(Json, event.get("body") or {}).get("content"),
        "start": event.get("start"),
        "end": event.get("end"),
        "isAllDay": event.get("isAllDay"),
        "isCancelled": event.get("isCancelled"),
        "location": cast(Json, event.get("location") or {}).get("displayName"),
        "organizer": address(event.get("organizer")),
        "attendees": sorted(
            (
                {
                    "address": address(guest),
                    "response": cast(Json, guest.get("status") or {}).get("response"),
                    "type": guest.get("type"),
                }
                for guest in cast(list[Json], event.get("attendees") or [])
            ),
            key=lambda guest: str(guest["address"]),
        ),
        "joinUrl": cast(Json, event.get("onlineMeeting") or {}).get("joinUrl"),
        "recurrence": event.get("recurrence"),
    }
