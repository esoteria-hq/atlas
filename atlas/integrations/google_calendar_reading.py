"""Reading Google Calendar into the Rolodex: the meetings on the user's primary calendar within a
time window, each occurrence of a repeating event on its own, a page at a time; a sync token for a
window as of now; and a page of what changed since one. Only who, when, the title and the
iCalendar UID are read, never a description or notes."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, cast

import httpx

from atlas.integrations.calendar_types import Attendee, CalendarMeeting
from atlas.integrations.errors import provider_error

type Json = dict[str, Any]

_EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
_PAGE = 2500
# What reading takes of an event (Google's partial response), and of a page.
_ITEM = "id,iCalUID,status,summary,start,organizer,attendees,recurringEventId,originalStartTime"
_FIELDS = f"items({_ITEM}),nextPageToken,nextSyncToken"


@dataclass(frozen=True)
class Changes:
    """One page of what changed on the calendar since a sync token."""

    meetings: list[CalendarMeeting]
    # The next page's token; None after the last, which gives the new sync token.
    page_token: str | None
    sync_token: str | None


async def meetings_between(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    since: float,
    before: float,
    page_token: str | None,
) -> tuple[list[CalendarMeeting], str | None]:
    """One page of the meetings from `since` to before `before` (Unix seconds), each occurrence
    of a repeating event on its own and the cancelled ones as cancelled, and the next page's
    token (None after the last). Raises ProviderError."""
    params: Json = {
        "singleEvents": "true",
        "showDeleted": "true",
        "timeMin": _moment(since),
        "timeMax": _moment(before),
        "maxResults": _PAGE,
        "fields": _FIELDS,
    }
    found = await _get(http, access_token, params, page_token)
    return _meetings(found), _text(found.get("nextPageToken"))


async def sync_page(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    since: float,
    until: float,
    page_token: str | None,
) -> tuple[str | None, str | None]:
    """One page of a full listing from `since` to before `until` (Unix seconds), taken only for
    the sync token its last page gives: the next page's token, or that sync token. What changes
    after it is what changed since it. Raises ProviderError."""
    params: Json = {
        "singleEvents": "true",
        "timeMin": _moment(since),
        "timeMax": _moment(until),
        "maxResults": _PAGE,
        "fields": "nextPageToken,nextSyncToken",
    }
    found = await _get(http, access_token, params, page_token)
    return _text(found.get("nextPageToken")), _text(found.get("nextSyncToken"))


async def changes(
    http: httpx.AsyncClient, access_token: str, sync_token: str, *, page_token: str | None
) -> Changes | None:
    """One page of the meetings changed since `sync_token`, the cancelled ones as cancelled;
    None when Google no longer honours the token. Raises ProviderError."""
    params: Json = {
        "singleEvents": "true",
        "syncToken": sync_token,
        "maxResults": _PAGE,
        "fields": _FIELDS,
    }
    if page_token:
        params["pageToken"] = page_token
    response = await http.get(
        _EVENTS, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.status_code == 410:
        return None
    if response.is_error:
        raise provider_error("Google", response)
    found: Json = response.json() if response.content else {}
    return Changes(
        _meetings(found), _text(found.get("nextPageToken")), _text(found.get("nextSyncToken"))
    )


def _meetings(found: Json) -> list[CalendarMeeting]:
    return [_meeting(item) for item in cast(list[Json], found.get("items") or [])]


def _meeting(item: Json) -> CalendarMeeting:
    if item.get("status") == "cancelled":
        return CalendarMeeting(str(item["id"]), 0.0, "", None, (), cancelled=True)
    organizer = cast(Json, item.get("organizer") or {})
    attendees = [
        Attendee(
            str(attendee["email"]),
            str(attendee.get("responseStatus") or "needsAction"),
            str(attendee.get("displayName") or ""),
        )
        for attendee in cast(list[Json], item.get("attendees") or [])
        if not attendee.get("resource") and _a_person(str(attendee.get("email") or ""))
    ]
    organizer_email = str(organizer.get("email") or "")
    original = item.get("originalStartTime")
    return CalendarMeeting(
        meeting_id=str(item["id"]),
        start=_start(cast(Json, item.get("start") or {})),
        title=str(item.get("summary") or ""),
        organizer=Attendee(organizer_email, "accepted", str(organizer.get("displayName") or ""))
        if _a_person(organizer_email)
        else None,
        attendees=tuple(attendees),
        ical_uid=str(item.get("iCalUID") or ""),
        original_start=_start(cast(Json, original)) if isinstance(original, dict) else None,
    )


def _a_person(email: str) -> bool:
    _, sep, domain = email.lower().rpartition("@")
    return (
        bool(sep)
        and domain != "calendar.google.com"
        and not domain.endswith(".calendar.google.com")
    )


def _start(value: Json) -> float:
    if "dateTime" in value:
        return datetime.fromisoformat(str(value["dateTime"]).replace("Z", "+00:00")).timestamp()
    day = date.fromisoformat(str(value.get("date") or "1970-01-01"))
    return datetime.combine(day, time(), tzinfo=UTC).timestamp()


def _moment(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value: object) -> str | None:
    return str(value) if value else None


async def _get(
    http: httpx.AsyncClient, access_token: str, params: Json, page_token: str | None
) -> Json:
    if page_token:
        params = {**params, "pageToken": page_token}
    response = await http.get(
        _EVENTS, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise provider_error("Google", response)
    return response.json() if response.content else {}
