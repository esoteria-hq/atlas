"""Outlook calendar over Microsoft Graph: events in a range (each with the zone it was set in),
free/busy and working hours (getSchedule), and changes.
Graph tells an event's guests of every change itself; a change the rep must approve first reaches
this module only after they have."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, cast
from zoneinfo import ZoneInfo

import httpx

from atlas.integrations import graph_stamps
from atlas.integrations.calendar_types import (
    Attendee,
    CalendarEvent,
    EventFields,
    EventListing,
    WorkingHours,
)
from atlas.integrations.errors import MeetingCancelled, provider_error
from atlas.integrations.microsoft import GRAPH
from atlas.integrations.outlook_zones import outlook_zone
from atlas.integrations.url_parts import segment
from atlas.integrations.windows_zones import iana_zone

type Json = dict[str, Any]

# Graph's attendee answers, as Atlas names them (Google's words).
RESPONSES = {
    "accepted": "accepted",
    "declined": "declined",
    "tentativelyAccepted": "tentative",
    "organizer": "accepted",
}
_RESPOND = {"accepted": "accept", "declined": "decline", "tentative": "tentativelyAccept"}
PRIMARY = "primary"
# What getSchedule answers at once: up to 20 people, a window under 62 days.
_SCHEDULES_AT_ONCE = 20
_SCHEDULE_SPAN = timedelta(days=61)
# Statuses that leave time free; working elsewhere is still working (Graph's view shows it 0).
_FREE = {"free", "workingElsewhere"}
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class Schedules:
    """What getSchedule showed: each person's busy times (None for one Graph couldn't give for
    any part of the window) and the working hours of each whose schedule gave them."""

    busy: dict[str, list[tuple[datetime, datetime]] | None]
    working_hours: dict[str, WorkingHours]


async def events(
    http: httpx.AsyncClient, access_token: str, *, start: datetime, end: datetime
) -> EventListing:
    """The rep's events between `start` and `end` on their calendar, up to 250."""
    params = {
        "startDateTime": _utc(start),
        "endDateTime": _utc(end),
        "$top": 250,
        "$orderby": "start/dateTime",
    }
    found = await _call(http, access_token, "GET", "/me/calendarView", params=params)
    listed = [_event(item) for item in found.get("value", []) if not item.get("isCancelled")]
    return EventListing(listed, "@odata.nextLink" in found)


async def event(http: httpx.AsyncClient, access_token: str, event_id: str) -> CalendarEvent:
    found = await _call(http, access_token, "GET", f"/me/events/{segment(event_id)}")
    if found.get("isCancelled"):
        raise MeetingCancelled
    return _event(found)


async def busy(
    http: httpx.AsyncClient,
    access_token: str,
    people: list[str],
    *,
    start: datetime,
    end: datetime,
) -> Schedules:
    """Each person's busy times (the rep's own address included); None for one whose calendar
    the rep can't see, or whose schedule Graph couldn't give for any part of the window, as a
    part with no answer is not free time; and each one's working hours where Graph gives them.
    Graph answers for up to 20 people and under 62 days at once, so more people or a longer
    window are asked in parts."""
    found: dict[str, list[tuple[datetime, datetime]]] = {person: [] for person in people}
    hours: dict[str, WorkingHours] = {}
    unknown: set[str] = set()
    groups = [people[n : n + _SCHEDULES_AT_ONCE] for n in range(0, len(people), _SCHEDULES_AT_ONCE)]
    for group in groups:
        for part in _parts(start, end):
            body = {
                "schedules": group,
                "startTime": {"dateTime": _utc(part[0]), "timeZone": "UTC"},
                "endTime": {"dateTime": _utc(part[1]), "timeZone": "UTC"},
                "availabilityViewInterval": 15,
            }
            answer = await _call(http, access_token, "POST", "/me/calendar/getSchedule", body=body)
            answered: set[str] = set()
            for schedule in answer.get("value", []):
                scheduled = str(schedule.get("scheduleId", "")).lower()
                who = next((p for p in group if p.lower() == scheduled), None)
                if who is not None and not schedule.get("error"):
                    answered.add(who)
                    found[who] += _busy_items(schedule)
                    kept = _working_hours(schedule.get("workingHours"))
                    if kept is not None:
                        hours[who] = kept
            unknown.update(person for person in group if person not in answered)
    busy = {person: None if person in unknown else found[person] for person in people}
    return Schedules(busy, hours)


def _working_hours(given: object) -> WorkingHours | None:
    """Graph's workingHours as Atlas keeps them; None when absent, or in a zone or shape Atlas
    can't read (a custom zone)."""
    if not isinstance(given, dict):
        return None
    hours = cast(Json, given)
    zone = iana_zone(str(cast(Json, hours.get("timeZone") or {}).get("name", "")))
    days = frozenset(_DAYS.index(d) for d in hours.get("daysOfWeek", []) if d in _DAYS)
    try:
        start = time.fromisoformat(str(hours.get("startTime", ""))[:8])
        end = time.fromisoformat(str(hours.get("endTime", ""))[:8])
    except ValueError:
        return None
    if not zone or not days or end <= start:
        return None
    return WorkingHours(days, start, end, zone)


def _parts(start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """The window in parts getSchedule takes, in order."""
    starts = [start]
    while starts[-1] + _SCHEDULE_SPAN < end:
        starts.append(starts[-1] + _SCHEDULE_SPAN)
    return [(each, min(end, each + _SCHEDULE_SPAN)) for each in starts]


def _busy_items(schedule: Json) -> list[tuple[datetime, datetime]]:
    return [
        (_when(item["start"]), _when(item["end"]))
        for item in schedule.get("scheduleItems", [])
        if item.get("status") not in _FREE
    ]


async def create(
    http: httpx.AsyncClient,
    access_token: str,
    fields: EventFields,
    *,
    zone: ZoneInfo | None,
    request_id: str | None = None,
    stamp: str | None = None,
) -> str:
    """The new event's id, its times in `zone` (UTC when None); Graph invites its guests. Asked
    again with the same `request_id` (Graph's transactionId), Graph makes no second event; `stamp`,
    its card's id, is what `find_created` finds it by."""
    body = _body(fields, new=True, zone=zone)
    if request_id:
        body["transactionId"] = request_id
    if stamp:
        body["singleValueExtendedProperties"] = graph_stamps.stamped(stamp)
    created = await _call(http, access_token, "POST", "/me/events", body=body)
    return str(created["id"])


async def find_created(http: httpx.AsyncClient, access_token: str, stamp: str) -> str | None:
    """The id of the event carrying `stamp`; None when there is none. Raises ProviderError."""
    params = {"$filter": graph_stamps.carrying(stamp), "$select": "id", "$top": 1}
    found: list[Json] = (await _call(http, access_token, "GET", "/me/events", params=params)).get(
        "value", []
    )
    return str(found[0]["id"]) if found else None


async def update(
    http: httpx.AsyncClient,
    access_token: str,
    event_id: str,
    fields: EventFields,
    *,
    zone: ZoneInfo | None,
) -> str:
    """The event moved or changed, any new times in `zone` (UTC when None)."""
    await _call(
        http,
        access_token,
        "PATCH",
        f"/me/events/{segment(event_id)}",
        body=_body(fields, new=False, zone=zone),
    )
    return event_id


async def cancel(
    http: httpx.AsyncClient, access_token: str, event_id: str, *, tell_guests: bool
) -> str:
    """Take it off the rep's calendar. A meeting the rep organizes is cancelled for its guests
    (time with nobody else is just removed); one they were invited to is declined, telling its
    organizer, as Graph lets only the organizer cancel."""
    path = f"/me/events/{segment(event_id)}"
    found = await _call(http, access_token, "GET", path, params={"$select": "isOrganizer"})
    if found.get("isOrganizer") is False:
        await _call(http, access_token, "POST", f"{path}/decline", body={"sendResponse": True})
    elif tell_guests:
        await _call(http, access_token, "POST", f"{path}/cancel", body={"comment": ""})
    else:
        await _call(http, access_token, "DELETE", path)
    return event_id


async def respond(http: httpx.AsyncClient, access_token: str, event_id: str, response: str) -> str:
    """Answer an invite; its organizer is told."""
    path = f"/me/events/{segment(event_id)}/{_RESPOND[response]}"
    await _call(http, access_token, "POST", path, body={"sendResponse": True})
    return event_id


async def _call(
    http: httpx.AsyncClient,
    access_token: str,
    method: str,
    path: str,
    *,
    params: Json | None = None,
    body: Json | None = None,
) -> Json:
    response = await http.request(
        method,
        GRAPH + path,
        params=params,
        json=body,
        headers={"Authorization": f"Bearer {access_token}", "Prefer": 'outlook.timezone="UTC"'},
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.json() if response.content else {}


def _body(fields: EventFields, *, new: bool, zone: ZoneInfo | None) -> Json:
    body: Json = {}
    if fields.title is not None:
        body["subject"] = fields.title
    if fields.start is not None:
        body["start"] = _wall(fields.start, zone)
    if fields.end is not None:
        body["end"] = _wall(fields.end, zone)
    if fields.attendees is not None:
        body["attendees"] = [
            {"emailAddress": {"address": email}, "type": "required"} for email in fields.attendees
        ]
    if fields.location is not None:
        body["location"] = {"displayName": fields.location}
    if fields.description is not None:
        body["body"] = {"contentType": "Text", "content": fields.description}
    if new and fields.add_meet:
        body |= {"isOnlineMeeting": True, "onlineMeetingProvider": "teamsForBusiness"}
    return body


def _event(item: Json) -> CalendarEvent:
    organizer = str(item.get("organizer", {}).get("emailAddress", {}).get("address", ""))
    attendees = [
        Attendee(
            str(a.get("emailAddress", {}).get("address", "")),
            RESPONSES.get(str(a.get("status", {}).get("response", "")), "needsAction"),
            graph_name(a.get("emailAddress", {})),
        )
        for a in item.get("attendees", [])
    ]
    meeting: Json = item.get("onlineMeeting") or {}
    return CalendarEvent(
        event_id=str(item["id"]),
        calendar_id=PRIMARY,
        title=str(item.get("subject", "")),
        start=_when(item.get("start", {})),
        end=_when(item.get("end", {})),
        all_day=bool(item.get("isAllDay")),
        location=str(cast(Json, item.get("location") or {}).get("displayName", "")),
        description=str(item.get("bodyPreview", "")),
        meeting_link=str(meeting.get("joinUrl", "")),
        organizer=organizer,
        attendees=attendees,
        response=RESPONSES.get(
            str(cast(Json, item.get("responseStatus") or {}).get("response")), "needsAction"
        ),
        link=str(item.get("webLink", "")),
        zone=iana_zone(str(item.get("originalStartTimeZone", ""))),
    )


def graph_name(email: Json) -> str:
    """The name Graph gives someone's `emailAddress`; "" when it knows none, as it then gives
    the address as the name."""
    address, name = str(email.get("address") or ""), str(email.get("name") or "")
    return "" if name.lower() == address.lower() else name


def _when(value: Json) -> datetime:
    """A Graph date-time in UTC (as asked for with Prefer)."""
    text = str(value.get("dateTime", "1970-01-01T00:00:00"))[:26]
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _wall(moment: datetime, zone: ZoneInfo | None) -> Json:
    """The moment as Graph's date-time: the clock in the zone of Graph's that keeps `zone`'s,
    named; UTC when there is none, which still names the same moment."""
    graphs = outlook_zone(zone, moment) if zone else None
    if graphs is None:
        return {"dateTime": _utc(moment), "timeZone": "UTC"}
    local = moment.astimezone(ZoneInfo(graphs)).replace(tzinfo=None).isoformat()
    return {"dateTime": local, "timeZone": graphs}


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(tzinfo=None).isoformat()
