"""Google Calendar: events across the account's calendars (each with its own zone or its
calendar's), free/busy, and changes (the caller has the user's approval when guests are told)."""

import asyncio
import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any

import httpx

from atlas import time_zones
from atlas.integrations.calendar_types import (
    Attendee,
    BusyTimes,
    CalendarEvent,
    EventFields,
    EventListing,
)
from atlas.integrations.errors import MeetingCancelled, ProviderError, provider_error
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_BASE = "https://www.googleapis.com/calendar/v3"


# The calendars that are the user's own time: their primary one and those they own or write to; a
# coworker's, a room's or a feed is read-only.
_OWN_ROLES = frozenset({"owner", "writer"})
# A calendar's refusals that leave the account's other calendars answering.
_ONE_CALENDARS = frozenset({"failed", "not_found", "not_allowed"})
_CALENDAR_LIST_FIELDS = "nextPageToken,items(id,summary,timeZone,primary,accessRole)"
_EVENT_FIELDS = (
    "id,status,summary,start(date,dateTime,timeZone),end(date,dateTime,timeZone),"
    "location,description,hangoutLink,htmlLink,"
    "organizer(email,self),attendees(email,responseStatus,displayName,self)"
)
_EVENTS_LIST_FIELDS = f"timeZone,nextPageToken,items({_EVENT_FIELDS})"


@dataclass(frozen=True)
class _Calendar:
    id: str
    name: str
    # Its IANA zone; "" when Google names none.
    zone: str


async def _own_calendars(http: httpx.AsyncClient, access_token: str) -> list[_Calendar]:
    items: list[Json] = []
    page: str | None = None
    while True:
        params: Json = {"fields": _CALENDAR_LIST_FIELDS}
        if page:
            params["pageToken"] = page
        listed = await _call(http, access_token, "GET", "/users/me/calendarList", params=params)
        items += listed.get("items", [])
        page = listed.get("nextPageToken")
        if not page:
            break
    own = [item for item in items if item.get("primary") or item.get("accessRole") in _OWN_ROLES]
    own.sort(key=lambda item: not item.get("primary"))
    return [
        _Calendar(
            str(item["id"]), str(item.get("summary") or item["id"]), _zone(item.get("timeZone"))
        )
        for item in own
    ]


async def events(
    http: httpx.AsyncClient, access_token: str, *, start: datetime, end: datetime
) -> EventListing:
    """The events between `start` and `end` on the user's own calendars, up to 250 a calendar,
    each with its own zone or its calendar's, and the primary calendar's zone; one calendar that
    fails is named in `problems` while the others answer. Raises ProviderError when every one
    fails."""
    own = await _own_calendars(http, access_token)
    params = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": 250,
        "fields": _EVENTS_LIST_FIELDS,
    }
    listed = await asyncio.gather(
        *(_calendar_events(http, access_token, calendar.id, params) for calendar in own)
    )
    failed = [page for page in listed if isinstance(page, ProviderError)]
    if failed and len(failed) == len(listed):
        raise failed[0]
    pages = [
        (calendar.id, calendar.zone or _zone(page.get("timeZone")), page)
        for calendar, page in zip(own, listed, strict=True)
        if isinstance(page, dict)
    ]
    found = [
        _event(item, calendar_id, calendar_zone)
        for calendar_id, calendar_zone, page in pages
        for item in page.get("items", [])
        if item.get("status") != "cancelled"
    ]
    cut = any("nextPageToken" in page for _, _, page in pages)
    problems = [
        f"the calendar {calendar.name}: {page}"
        for calendar, page in zip(own, listed, strict=True)
        if isinstance(page, ProviderError)
    ]
    primary = own[0].zone if own else ""
    return EventListing(sorted(found, key=lambda event: event.start), cut, problems, primary)


async def _calendar_events(
    http: httpx.AsyncClient, access_token: str, calendar_id: str, params: Json
) -> Json | ProviderError:
    try:
        path = f"/calendars/{segment(calendar_id)}/events"
        return await _call(http, access_token, "GET", path, params=params)
    except ProviderError as error:
        if error.kind not in _ONE_CALENDARS:
            raise
        return error


async def event(
    http: httpx.AsyncClient, access_token: str, calendar_id: str, event_id: str
) -> CalendarEvent:
    found = await _call(
        http,
        access_token,
        "GET",
        f"/calendars/{segment(calendar_id)}/events/{segment(event_id)}",
        params={"fields": _EVENT_FIELDS},
    )
    if found.get("status") == "cancelled":
        raise MeetingCancelled
    return _event(found, calendar_id)


async def primary_events(
    http: httpx.AsyncClient, access_token: str, *, start: datetime, end: datetime
) -> EventListing:
    """The connected account's main calendar, with recurring instances expanded."""
    params = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": 250,
        "fields": _EVENTS_LIST_FIELDS,
    }
    page = await _call(http, access_token, "GET", "/calendars/primary/events", params=params)
    found = [
        _event(item, "primary")
        for item in page.get("items", [])
        if item.get("status") != "cancelled"
    ]
    return EventListing(found, "nextPageToken" in page)


async def busy(
    http: httpx.AsyncClient,
    access_token: str,
    guests: list[str],
    *,
    start: datetime,
    end: datetime,
) -> BusyTimes:
    """The user's busy times across their own calendars, and each guest's (an address names their
    primary calendar; None for one the account can't see). Google answers a calendar it couldn't
    read with `errors` beside the others' times, so one of the user's own that does is named in
    `problems` rather than taken as free. Raises ProviderError."""
    own = await _own_calendars(http, access_token)
    seen = await _free_busy(
        http, access_token, [*(calendar.id for calendar in own), *guests], start=start, end=end
    )
    mine: list[tuple[datetime, datetime]] = []
    problems: list[str] = []
    for calendar in own:
        times = seen[calendar.id]
        if isinstance(times, str):
            problems.append(
                f"the calendar {calendar.name}: Google couldn't say when it is busy ({times}), so"
                " these free times may overlap its events."
            )
        else:
            mine += times
    unseen = bool(own) and len(problems) == len(own)
    guests_seen = {guest: _seen(seen[guest]) for guest in guests}
    primary = own[0].zone if own else ""
    return BusyTimes(None if unseen else mine, guests_seen, problems, primary)


def _seen(
    times: list[tuple[datetime, datetime]] | str,
) -> list[tuple[datetime, datetime]] | None:
    return None if isinstance(times, str) else times


async def _free_busy(
    http: httpx.AsyncClient, access_token: str, ids: list[str], *, start: datetime, end: datetime
) -> dict[str, list[tuple[datetime, datetime]] | str]:
    body = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "items": [{"id": i} for i in ids],
    }
    answer = await _call(http, access_token, "POST", "/freeBusy", body=body)
    calendars: Json = answer.get("calendars", {})
    seen: dict[str, list[tuple[datetime, datetime]] | str] = {}
    for calendar_id in ids:
        entry: Json = calendars.get(calendar_id.lower(), calendars.get(calendar_id, {}))
        errors: list[Json] = entry.get("errors", [])
        if errors:
            seen[calendar_id] = str(errors[0].get("reason") or "error")
        else:
            seen[calendar_id] = [
                (_moment(span["start"]), _moment(span["end"])) for span in entry.get("busy", [])
            ]
    return seen


async def create(
    http: httpx.AsyncClient,
    access_token: str,
    calendar_id: str,
    fields: EventFields,
    *,
    notify: bool,
    request_id: str | None = None,
) -> str:
    """The new event's id. Raises ProviderError."""
    params: Json = {
        "sendUpdates": "all" if notify else "none",
        "conferenceDataVersion": 1,
        "fields": "id",
    }
    body = _body(fields)
    if request_id:
        body["id"] = request_id
    response = await http.request(
        "POST",
        _BASE + f"/calendars/{segment(calendar_id)}/events",
        params=params,
        json=body,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    # A retried insert with our unique id refers to the same event and sends no new invite.
    if response.status_code == 409 and request_id:
        return request_id
    if response.is_error:
        raise provider_error("Google", response)
    return str(response.json()["id"])


def event_id_for(stamp: str) -> str:
    """The id Atlas gives the event a card makes, from its card stamp. Google takes an event id of
    5 to 1024 of the characters a-v and 0-9; a card's id (a uuid's hex) already is one, any other
    stamp is hashed into one."""
    if re.fullmatch(r"[a-v0-9]{5,1024}", stamp):
        return stamp
    return hashlib.sha256(stamp.encode()).hexdigest()


async def made(
    http: httpx.AsyncClient, access_token: str, calendar_id: str, event_id: str
) -> str | None:
    """`event_id` when the event was made (cancelled since included: it was sent); None when
    Google has no such event. Raises ProviderError."""
    try:
        await _call(
            http,
            access_token,
            "GET",
            f"/calendars/{segment(calendar_id)}/events/{segment(event_id)}",
            params={"fields": "id"},
        )
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    return event_id


async def update(
    http: httpx.AsyncClient,
    access_token: str,
    calendar_id: str,
    event_id: str,
    fields: EventFields,
    *,
    notify: bool,
) -> str:
    """Change only the fields given; a guest kept on a new guest list keeps all Google holds on
    them (their answer, optional, comment, guests they bring). Raises ProviderError."""
    params: Json = {
        "sendUpdates": "all" if notify else "none",
        "conferenceDataVersion": 1,
        "fields": "id",
    }
    path = f"/calendars/{segment(calendar_id)}/events/{segment(event_id)}"
    body = _body(fields)
    for name in ("start", "end"):
        if name in body:
            # A patch merges into the time it had: an all-day event's date is cleared, as a time
            # is a date or a dateTime, never both.
            body[name]["date"] = None
    if fields.attendees is not None:
        # A patch replaces an array whole, so each guest kept is sent back as Google holds them.
        held = {
            str(guest["email"]).lower(): guest
            for guest in (
                await _call(http, access_token, "GET", path, params={"fields": "attendees"})
            ).get("attendees", [])
        }
        body["attendees"] = [
            held.get(email.lower(), {"email": email}) for email in fields.attendees
        ]
    await _call(http, access_token, "PATCH", path, params=params, body=body)
    return event_id


async def cancel(
    http: httpx.AsyncClient,
    access_token: str,
    calendar_id: str,
    event_id: str,
    *,
    notify: bool,
    account: str,
) -> str:
    """Take it off the calendar. A meeting this calendar organizes (Google's `organizer.self`) is
    deleted, cancelling it for its guests when `notify`; one someone else organized is declined
    through the guest marked as the user, its organizer told when `notify`, as deleting an invite
    would only drop it from the user's calendar and tell no one. Raises ProviderError."""
    path = f"/calendars/{segment(calendar_id)}/events/{segment(event_id)}"
    params = {"sendUpdates": "all" if notify else "none"}
    found = await _call(
        http, access_token, "GET", path, params={"fields": "attendees,organizer(self)"}
    )
    held: list[Json] = found.get("attendees", [])
    own = _own_guest(held, account)
    # Google leaves `self` out when it is false; an event with no organizer is the calendar's own.
    organizer: Json = found.get("organizer") or {"self": True}
    if organizer.get("self") or own is None:
        await _call(http, access_token, "DELETE", path, params=params)
    else:
        attendees = [{**g, "responseStatus": "declined"} if g is own else g for g in held]
        await _call(
            http,
            access_token,
            "PATCH",
            path,
            params={**params, "fields": "id"},
            body={"attendees": attendees},
        )
    return event_id


async def respond(
    http: httpx.AsyncClient,
    access_token: str,
    calendar_id: str,
    event_id: str,
    *,
    account: str,
    response: str,
) -> str:
    """Answer an invite as `account`, through the guest Google marks as this calendar's own
    (`self`: the user invited through a group or under another address), else the one of
    `account`'s address; every other guest is sent back as Google holds them, as a patch replaces
    the guest list whole. Its organizer is told. Raises ProviderError."""
    path = f"/calendars/{segment(calendar_id)}/events/{segment(event_id)}"
    held: list[Json] = (
        await _call(http, access_token, "GET", path, params={"fields": "attendees"})
    ).get("attendees", [])
    own = _own_guest(held, account)
    attendees = [{**g, "responseStatus": response} if g is own else g for g in held]
    if own is None:
        attendees.append({"email": account, "responseStatus": response})
    await _call(
        http,
        access_token,
        "PATCH",
        path,
        params={"sendUpdates": "all", "fields": "id"},
        body={"attendees": attendees},
    )
    return event_id


def _own_guest(held: list[Json], account: str) -> Json | None:
    return next((g for g in held if g.get("self")), None) or next(
        (g for g in held if str(g.get("email", "")).lower() == account), None
    )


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
        _BASE + path,
        params=params,
        json=body,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.is_error:
        raise provider_error("Google", response)
    return response.json() if response.content else {}


def _body(fields: EventFields) -> Json:
    body: Json = {}
    if fields.title is not None:
        body["summary"] = fields.title
    if fields.start is not None:
        body["start"] = {"dateTime": fields.start.isoformat()}
    if fields.end is not None:
        body["end"] = {"dateTime": fields.end.isoformat()}
    if fields.attendees is not None:
        body["attendees"] = [{"email": email} for email in fields.attendees]
    if fields.location is not None:
        body["location"] = fields.location
    if fields.description is not None:
        body["description"] = fields.description
    if fields.add_meet:
        request = {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}
        body["conferenceData"] = {"createRequest": request}
    return body


def _event(item: Json, calendar_id: str, calendar_zone: str = "") -> CalendarEvent:
    all_day = "date" in item.get("start", {})
    own = next((a for a in item.get("attendees", []) if a.get("self")), None)
    # Google leaves `self` out when it is false; an event with no organizer is the calendar's own.
    organizes = (item.get("organizer") or {"self": True}).get("self")
    return CalendarEvent(
        event_id=str(item["id"]),
        calendar_id=calendar_id,
        title=str(item.get("summary", "")),
        start=_when(item.get("start", {})),
        end=_when(item.get("end", {})),
        all_day=all_day,
        location=str(item.get("location", "")),
        description=str(item.get("description", "")),
        meeting_link=str(item.get("hangoutLink", "")),
        organizer=str(item.get("organizer", {}).get("email", "")),
        attendees=[
            Attendee(
                str(a["email"]),
                str(a.get("responseStatus", "needsAction")),
                str(a.get("displayName") or ""),
            )
            for a in item.get("attendees", [])
        ],
        response=str(own.get("responseStatus", "needsAction"))
        if own
        else "accepted"
        if organizes
        else "needsAction",
        link=str(item.get("htmlLink", "")),
        zone=_zone(item.get("start", {}).get("timeZone")) or calendar_zone,
    )


def _when(value: Json) -> datetime:
    if "dateTime" in value:
        return _moment(value["dateTime"])
    return datetime.combine(date.fromisoformat(value.get("date", "1970-01-01")), time(), tzinfo=UTC)


def _zone(name: object) -> str:
    return (time_zones.current_name(name) or "") if isinstance(name, str) else ""


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
