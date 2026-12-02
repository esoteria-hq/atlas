"""Reading the Outlook calendar into the Rolodex over Microsoft Graph: the meetings in the calendar
view of a time window (each occurrence of a series on its own), a page at a time; a calendar view
delta link for a window as of now; and a page of what changed since one. Only who, when, the
subject and the iCalendar UID are read, never the body. Every id is immutable (`Prefer:
IdType="ImmutableId"`) and every time UTC."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

import httpx

from atlas.integrations import graph_pages
from atlas.integrations.calendar_types import Attendee, CalendarMeeting
from atlas.integrations.errors import provider_error
from atlas.integrations.outlook_calendar import RESPONSES, graph_name

type Json = dict[str, Any]

# What reading takes of an event in a calendar view.
_FIELDS = (
    "id,subject,start,isCancelled,organizer,attendees,responseStatus,iCalUId,type,originalStart"
)
# Every time in UTC.
_UTC = 'outlook.timezone="UTC"'


@dataclass(frozen=True)
class Changes:
    """One page of what changed in a calendar view since a delta link."""

    meetings: list[CalendarMeeting]
    # The next page's link; None after the last, which gives the new delta link.
    next_link: str | None
    delta_link: str | None


async def meetings_between(
    http: httpx.AsyncClient,
    access_token: str,
    account: str,
    *,
    since: float,
    before: float,
    link: str | None,
) -> tuple[list[CalendarMeeting], str | None]:
    """One page of the meetings from `since` to before `before` (Unix seconds) on `account`'s
    calendar, and the next page's link (None after the last); `link` is the page before's.
    Raises ProviderError."""
    params: Json | None = None
    if link is None:
        params = {
            "startDateTime": _moment(since),
            "endDateTime": _moment(before),
            "$select": _FIELDS,
            "$top": graph_pages.PAGE,
        }
    found = await graph_pages.get(
        http, access_token, link or "/me/calendarView", params, prefer=_UTC
    )
    return _meetings(found, account), _link(found, "@odata.nextLink")


async def delta_page(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    since: float,
    until: float,
    link: str | None,
) -> tuple[str | None, str | None]:
    """One page of a delta round over the calendar view from `since` to before `until` (Unix
    seconds), taken only for the delta link its last page gives: the next page's link, or that
    delta link. What changes after it is what changed since it. Raises ProviderError."""
    params = None if link else {"startDateTime": _moment(since), "endDateTime": _moment(until)}
    found = await graph_pages.get(
        http, access_token, link or "/me/calendarView/delta", params, prefer=_UTC
    )
    return _link(found, "@odata.nextLink"), _link(found, "@odata.deltaLink")


async def changes(
    http: httpx.AsyncClient, access_token: str, account: str, link: str
) -> Changes | None:
    """One page of the meetings changed in a calendar view since a delta link (or from a page's
    next link), the deleted ones as cancelled; None when Graph no longer honours the link.
    Raises ProviderError."""
    response = await graph_pages.fetch(http, access_token, link, None, prefer=_UTC)
    if graph_pages.sync_lost(response):
        return None
    if response.is_error:
        raise provider_error("Microsoft", response)
    found: Json = response.json()
    return Changes(
        _meetings(found, account),
        _link(found, "@odata.nextLink"),
        _link(found, "@odata.deltaLink"),
    )


def _meetings(found: Json, account: str) -> list[CalendarMeeting]:
    return [_meeting(item, account) for item in cast(list[Json], found.get("value") or [])]


def _meeting(item: Json, account: str) -> CalendarMeeting:
    """An event as reading takes it; the rep's own answer is the calendar's (responseStatus)."""
    if "@removed" in item or item.get("isCancelled"):
        return CalendarMeeting(str(item["id"]), 0.0, "", None, (), cancelled=True)
    own = RESPONSES.get(str(cast(Json, item.get("responseStatus") or {}).get("response")))
    attendees: list[Attendee] = []
    for attendee in cast(list[Json], item.get("attendees") or []):
        if attendee.get("type") == "resource":
            continue
        person = _attendee(attendee, "")
        if person is not None and person.email.lower() == account and own is not None:
            person = Attendee(person.email, own, person.name)
        if person is not None:
            attendees.append(person)
    original = item.get("originalStart")
    repeating = item.get("type") in ("occurrence", "exception") and original
    return CalendarMeeting(
        meeting_id=str(item["id"]),
        start=_seconds(cast(Json, item.get("start") or {})),
        title=str(item.get("subject") or ""),
        organizer=_attendee(cast(Json, item.get("organizer") or {}), "accepted"),
        attendees=tuple(attendees),
        ical_uid=str(item.get("iCalUId") or ""),
        original_start=_seconds({"dateTime": original}) if repeating else None,
    )


def _attendee(found: Json, response: str) -> Attendee | None:
    """Someone on an event (an attendee or the organizer), with their answer as Atlas names it
    (`response` when given, else theirs); None without an address."""
    email = cast(Json, found.get("emailAddress") or {})
    address = str(email.get("address") or "")
    if "@" not in address:
        return None
    said = str(cast(Json, found.get("status") or {}).get("response") or "")
    return Attendee(address, response or RESPONSES.get(said, "needsAction"), graph_name(email))


def _seconds(value: Json) -> float:
    """A Graph date-time in UTC (as asked for with Prefer), as Unix seconds."""
    text = str(value.get("dateTime") or "1970-01-01T00:00:00")[:26]
    parsed = datetime.fromisoformat(text)
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).timestamp()


def _moment(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _link(found: Json, name: str) -> str | None:
    link = found.get(name)
    return str(link) if link else None
