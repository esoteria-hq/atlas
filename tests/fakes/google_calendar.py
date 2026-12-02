"""The pretend Google Calendar: an account's calendar (its events, the engine's changes to them, and
when each occurrence last changed, for sync tokens) and how Google lists it. `FakeGoogle` serves
it; tests fill it.

    box.add(Event("kickoff", "Acme pilot kickoff", start, end,
                  attendees=[("Priya Shah <priya@acme.com>", "accepted")], rooms=["c_1@resource…"]))
    box.add(Event("sync", "Acme sync", start, end, every_week=4))   # four occurrences, weekly
    box.move("sync_20261008T150000Z", new_start, new_end)            # one occurrence, or an event
    box.cancel("kickoff")
    box.cancel("sync")           # the whole repeating event: every occurrence, and the series
    box.touch("sync")            # new etag and updated on every occurrence, nothing else changed
    box.forget_sync()                                                # old sync tokens answer 410
    box.lists("dana@acme.com", "Dana", "reader")      # another calendar on the account's list

Every calendar on the account's list besides its own (a coworker's, a room, a shared team
calendar) holds the events of the fake calendar of that id, `fake.calendar(calendar_id)`; one
listed with `refused` answers that status, and free/busy names it under `errors`. The list itself
comes two calendars a page, as Google may give fewer than `maxResults`, its primary calendar
first, each with the account's `accessRole` on it. A calendar given a `zone` names it as its
`timeZone` on the list and on each listing of its events, and an event given one names it on
its start and end, as Google does for an event made in another zone; neither is named otherwise.

An attendee or the organizer may be written "Name <address>"; the organizer is the calendar's
account unless named. What else Google holds on a guest is in `guest_fields`, by address, and
the guest marked as the calendar's own (`self`) is its account, or `own` when it was invited
under another address. A change is made as Google makes it: a patch merges into an object,
replaces an array whole, and is refused for a time that is both a date and a dateTime or a
start and end that form no range. Free/busy answers the account's calendars and those it lists
from their events, and other people from `fake.busy`.

A repeating event's occurrences have Google's instance ids (the event's id and the occurrence's
original start in UTC) and name their series and original start; every one carries the event's
iCalendar UID (`ical_uid`, else "<event id>@google.com"). Each occurrence carries Google's
`etag` and `updated`, which change with every change to it, and with `touch` when nothing a
person sees did (as Google rewrites a whole series' when its organizer's calendar saves it again).
To change a whole series, change its `Event` and `touch` it.

A listing by `timeMin` and `timeMax` gives every occurrence overlapping the window (cancelled ones
only with `showDeleted`), `maxResults` a page with the next page's token; sorted by start with
`orderBy`, and without it the last page gives a sync token. A listing by `syncToken` gives every
occurrence changed since that token, oldest change first, a cancelled one as Google gives it (its
id, its status, and an occurrence's series and original start)."""

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from typing import Any

import httpx

type Json = dict[str, Any]

# When the first change was recorded: each later one is a second after it.
_STAMPED_FROM = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class Event:
    """One event on a fake calendar. `attendees` are (email, response) pairs; the organizer is the
    calendar's account unless named."""

    event_id: str
    title: str
    start: datetime
    end: datetime
    attendees: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    organizer: str = ""
    location: str = ""
    description: str = ""
    meet_link: str = ""
    all_day: bool = False
    # How many times it happens, a week apart; more than once makes it a repeating event.
    every_week: int = 1
    # The rooms booked for it, which Google lists among its attendees as resources.
    rooms: list[str] = field(default_factory=list[str])
    # Its iCalendar UID, which every calendar invited to it holds (Google's iCalUID, one for a
    # whole repeating event); "<event id>@google.com" unless given.
    ical_uid: str = ""
    # More of what Google keeps on a guest (optional, comment, additionalGuests), by address.
    guest_fields: dict[str, Json] = field(default_factory=dict[str, Json])
    # The address this calendar's copy marks as its own (`self`), when the account was invited
    # under another (through a group, as an alias).
    own: str = ""
    # The IANA zone its times were set in (Google's start.timeZone); "" leaves it unnamed.
    zone: str = ""

    @property
    def uid(self) -> str:
        return self.ical_uid or f"{self.event_id}@google.com"


@dataclass(frozen=True)
class CalendarChange:
    """A change the engine made: how (POST, PATCH, DELETE), which event, what it sent, and
    whether Google was asked to tell the guests (`sendUpdates`)."""

    method: str
    event_id: str
    body: Json
    send_updates: str


@dataclass(frozen=True)
class Listed:
    """A calendar on the account's list besides its own: its id, name and the account's
    `accessRole` (owner, writer, reader or freeBusyReader), and the status every request to it
    answers, when it fails."""

    calendar_id: str
    name: str
    access_role: str
    selected: bool = True
    refused: int | None = None


@dataclass(frozen=True)
class Occurrence:
    """An event, or one occurrence of a repeating one, as the calendar holds it now."""

    occurrence_id: str
    event: Event
    start: datetime
    end: datetime
    # The occurrence's original start, for one of a repeating event.
    original: datetime | None = None
    cancelled: bool = False
    # Which change it last had: its etag and its updated time.
    stamp: int = 0


class CalendarBox:
    """One account's calendar: its events, the changes the engine made to it, and the moves and
    cancellations a test made, each numbered in order for sync tokens."""

    def __init__(self, address: str) -> None:
        self.address = address
        self.events: list[Event] = []
        self.changes: list[CalendarChange] = []
        # Sync tokens handed out before the last `forget_sync` are gone.
        self.sync_era = 0
        self.serial = 0
        self._changed: dict[str, int] = {}
        self._moved: dict[str, tuple[datetime, datetime]] = {}
        self._cancelled: set[str] = set()
        self.listed: list[Listed] = []
        # The calendar's own IANA zone (its `timeZone`); "" leaves it unnamed.
        self.zone = ""
        # The status every new event's insert is refused with, while a test sets it.
        self.refuse_inserts: int | None = None
        # The status every read of one event is refused with, while a test sets it.
        self.refuse_reads: int | None = None

    def lists(
        self,
        calendar_id: str,
        name: str,
        access_role: str,
        *,
        selected: bool = True,
        refused: int | None = None,
    ) -> None:
        """Put another calendar on the account's list (Google's calendarList)."""
        self.listed.append(Listed(calendar_id, name, access_role, selected, refused))

    def other(self, calendar_id: str) -> Listed | None:
        """The listed calendar of `calendar_id`, if the account lists it."""
        return next((c for c in self.listed if c.calendar_id == calendar_id), None)

    def add(self, *events: Event) -> None:
        self.events.extend(events)
        for event in events:
            for occurrence in _occurrences(event):
                self._change(occurrence.occurrence_id)

    def find(self, event_id: str) -> Event | None:
        return next((event for event in self.events if event.event_id == event_id), None)

    def move(self, occurrence_id: str, start: datetime, end: datetime) -> None:
        """Move an event, or one occurrence of a repeating one."""
        self._moved[occurrence_id] = (start, end)
        self._change(occurrence_id)

    def cancel(self, occurrence_id: str) -> None:
        """Cancel an event, one occurrence of a repeating one, or a whole repeating one (by its
        id): every occurrence of it, and the series, read by its id, cancelled."""
        whole = self.find(occurrence_id)
        if whole is not None and whole.every_week > 1:
            self._cancelled.add(occurrence_id)
            for occurrence in _occurrences(whole):
                self.cancel(occurrence.occurrence_id)
            return
        self._cancelled.add(occurrence_id)
        self._change(occurrence_id)

    def touch(self, event_id: str) -> None:
        """Change every occurrence of the event (or the event) as Google records a change: its
        etag and updated time, whether or not anything else changed."""
        event = self.find(event_id)
        assert event is not None, event_id
        for occurrence in _occurrences(event):
            self._change(occurrence.occurrence_id)

    def is_cancelled(self, event_id: str) -> bool:
        return event_id in self._cancelled

    def forget_sync(self) -> None:
        """Google no longer honours the sync tokens handed out so far."""
        self.sync_era += 1

    def occurrences(self) -> list[Occurrence]:
        """Every event and occurrence as it stands now, cancelled ones included."""
        found: list[Occurrence] = []
        for event in self.events:
            for occurrence in _occurrences(event):
                key = occurrence.occurrence_id
                start, end = self._moved.get(key, (occurrence.start, occurrence.end))
                found.append(
                    replace(
                        occurrence,
                        start=start,
                        end=end,
                        cancelled=key in self._cancelled,
                        stamp=self._changed.get(key, 0),
                    )
                )
        return found

    def changed_since(self, serial: int) -> list[Occurrence]:
        """Every occurrence changed after `serial`, oldest change first."""
        changed = [o for o in self.occurrences() if self._changed[o.occurrence_id] > serial]
        return sorted(changed, key=lambda o: self._changed[o.occurrence_id])

    def _change(self, occurrence_id: str) -> None:
        self.serial += 1
        self._changed[occurrence_id] = self.serial


def calendar_list_page(box: CalendarBox, params: httpx.QueryParams) -> httpx.Response:
    """Google's calendarList for the account, two calendars a page."""
    own = {
        "id": box.address,
        "summary": box.address,
        "primary": True,
        "selected": True,
        **({"timeZone": box.zone} if box.zone else {}),
    }
    items = [
        {**own, "accessRole": "owner"},
        *(
            {
                "id": c.calendar_id,
                "summary": c.name,
                "accessRole": c.access_role,
                "selected": c.selected,
            }
            for c in box.listed
        ),
    ]
    start = int(params.get("pageToken") or "0")
    page: Json = {"items": items[start : start + 2]}
    if start + 2 < len(items):
        page["nextPageToken"] = str(start + 2)
    return httpx.Response(200, json=page)


def events_page(box: CalendarBox, params: httpx.QueryParams) -> httpx.Response:
    """Google's answer to an events listing of the calendar: by window, or by sync token."""
    size = int(params.get("maxResults", "250"))
    start = int(params.get("pageToken") or "0")
    if "syncToken" in params:
        token = json.loads(base64.urlsafe_b64decode(params["syncToken"]))
        if token["era"] != box.sync_era:
            return error(410, "fullSyncRequired", "Sync token is no longer valid.")
        found = box.changed_since(int(token["serial"]))
    else:
        low = parse_time(params["timeMin"]) if "timeMin" in params else None
        high = parse_time(params["timeMax"]) if "timeMax" in params else None
        found = [
            o
            for o in box.occurrences()
            if (low is None or o.end > low)
            and (high is None or o.start < high)
            and (params.get("showDeleted") == "true" or not o.cancelled)
        ]
        if "orderBy" in params:
            found.sort(key=lambda o: o.start)
    page: Json = {"items": [occurrence_json(o, box.address) for o in found[start : start + size]]}
    if box.zone:
        page["timeZone"] = box.zone
    if start + size < len(found):
        page["nextPageToken"] = str(start + size)
    elif "orderBy" not in params:
        token = {"era": box.sync_era, "serial": box.serial}
        page["nextSyncToken"] = base64.urlsafe_b64encode(json.dumps(token).encode()).decode()
    return httpx.Response(200, json=page)


def occurrence_json(occurrence: Occurrence, account: str) -> Json:
    """An event or one occurrence as Google lists it; a cancelled one only by its id, its status
    and, for an occurrence, its series and original start."""
    repeating: Json = {}
    if occurrence.original is not None:
        repeating = {
            "recurringEventId": occurrence.event.event_id,
            "originalStartTime": {"dateTime": occurrence.original.isoformat()},
        }
    stamps = {
        "etag": f'"{occurrence.stamp}"',
        "updated": (_STAMPED_FROM + timedelta(seconds=occurrence.stamp)).isoformat(),
    }
    if occurrence.cancelled:
        return {"id": occurrence.occurrence_id, "status": "cancelled", **repeating, **stamps}
    shown = replace(
        occurrence.event,
        event_id=occurrence.occurrence_id,
        start=occurrence.start,
        end=occurrence.end,
        ical_uid=occurrence.event.uid,
    )
    return {**event_json(shown, account), **repeating, **stamps}


def event_json(event: Event, account: str) -> Json:
    organizer_name, organizer = _named(event.organizer or account)
    zone = {"timeZone": event.zone} if event.zone else {}
    when = (
        {
            "start": {"date": event.start.date().isoformat()},
            "end": {"date": event.end.date().isoformat()},
        }
        if event.all_day
        else {
            "start": {"dateTime": event.start.isoformat(), **zone},
            "end": {"dateTime": event.end.isoformat(), **zone},
        }
    )
    attendees: list[Json] = []
    for written, response in event.attendees:
        name, email = _named(written)
        attendees.append(
            {
                "email": email,
                "responseStatus": response,
                **({"displayName": name} if name else {}),
                **({"self": True} if email in (account, event.own) else {}),
                **({"organizer": True} if email == organizer else {}),
                **event.guest_fields.get(email, {}),
            }
        )
    attendees += [
        {"email": room, "resource": True, "responseStatus": "accepted"} for room in event.rooms
    ]
    return {
        "id": event.event_id,
        "iCalUID": event.uid,
        "status": "confirmed",
        "summary": event.title,
        "location": event.location,
        "description": event.description,
        "organizer": {
            "email": organizer,
            **({"displayName": organizer_name} if organizer_name else {}),
            **({"self": True} if organizer == account else {}),
        },
        "attendees": attendees,
        **({"hangoutLink": event.meet_link} if event.meet_link else {}),
        "htmlLink": f"https://www.google.com/calendar/event?eid={event.event_id}",
        **when,
    }


def event_from(event_id: str, body: Json) -> Event | str:
    """The event an insert makes; the refusal's message when Google would refuse it."""
    event = Event(event_id, "", datetime.min, datetime.min)
    refused = _set_times(event, body.get("start", {}), body.get("end", {}))
    if refused is not None:
        return refused
    _patch_fields(event, body)
    if "conferenceData" in body:
        event.meet_link = f"https://meet.google.com/{event_id}"
    return event


def patch_event(event: Event, body: Json) -> str | None:
    """Patch the event as Google does: an object's fields are merged into it (null clears one),
    an array is replaced whole. The refusal's message, the event unchanged, when Google refuses
    it: a time given as both `date` and `dateTime`, or a start and end that form no range
    (https://developers.google.com/workspace/calendar/api/v3/reference/events)."""
    start, end = _times(event)
    refused = _set_times(event, {**start, **body.get("start", {})}, {**end, **body.get("end", {})})
    if refused is not None:
        return refused
    _patch_fields(event, body)
    return None


def _times(event: Event) -> tuple[Json, Json]:
    if event.all_day:
        return {"date": event.start.date().isoformat()}, {"date": event.end.date().isoformat()}
    return {"dateTime": event.start.isoformat()}, {"dateTime": event.end.isoformat()}


def _set_times(event: Event, start: Json, end: Json) -> str | None:
    start = {name: value for name, value in start.items() if value is not None}
    end = {name: value for name, value in end.items() if value is not None}
    if any("date" in time and "dateTime" in time for time in (start, end)):
        return "Invalid start or end: a time is a date or a dateTime, not both."
    if ("date" in start) != ("date" in end):
        return "Start and end times must either both be date or both be dateTime."
    begins, ends = _moment(start), _moment(end)
    if ends <= begins:
        return "The specified time range is empty."
    event.start, event.end, event.all_day = begins, ends, "date" in start
    return None


def _moment(time: Json) -> datetime:
    if "date" in time:
        return datetime.fromisoformat(time["date"]).replace(tzinfo=UTC)
    return parse_time(time["dateTime"])


def _patch_fields(event: Event, body: Json) -> None:
    if "summary" in body:
        event.title = body["summary"]
    for name in ("location", "description"):
        if name in body:
            setattr(event, name, body[name])
    if "attendees" in body:
        # The array is replaced whole: what a guest's entry leaves out is gone.
        guests = [a for a in body["attendees"] if not a.get("resource")]
        event.rooms = [str(a["email"]) for a in body["attendees"] if a.get("resource")]
        event.attendees = [
            (str(a["email"]), str(a.get("responseStatus", "needsAction"))) for a in guests
        ]
        event.guest_fields = {
            str(a["email"]): {k: v for k, v in a.items() if k in _GUEST_FIELDS} for a in guests
        }


_GUEST_FIELDS = ("displayName", "optional", "comment", "additionalGuests")


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def event_answer(
    box: CalendarBox,
    method: str,
    event_id: str | None,
    params: httpx.QueryParams,
    body: Json | None,
    new_id: str,
) -> httpx.Response:
    """Google's answer to a request for the calendar's events, or one of them; an insert without
    an id of its own makes `new_id`."""
    notify = params.get("sendUpdates", "none")
    body = body or {}
    match method, event_id:
        case "GET", None:
            return events_page(box, params)
        case "POST", None:
            if box.refuse_inserts is not None:
                return error(box.refuse_inserts, "forbidden", "The calendar refused the event.")
            identity = str(body.get("id") or new_id)
            if box.find(identity):
                return error(409, "duplicate", "Already exists")
            created = event_from(identity, body)
            if isinstance(created, str):
                return error(400, "invalid", created)
            box.add(created)
            box.changes.append(CalendarChange("POST", created.event_id, body, notify))
            return httpx.Response(200, json=event_json(created, box.address))
        case _, str():
            return _one_event_answer(box, method, event_id, body, notify)
        case _:
            return error(404, "notFound", f"The fake has no {method} for the calendar's events.")


def _one_event_answer(
    box: CalendarBox, method: str, event_id: str, body: Json, notify: str
) -> httpx.Response:
    event = box.find(event_id)
    occurrence = next((o for o in box.occurrences() if o.occurrence_id == event_id), None)
    if event is None and occurrence is not None and method == "GET":
        # One occurrence of a repeating event, read by its own id.
        return httpx.Response(200, json=occurrence_json(occurrence, box.address))
    if event is None:
        return (
            error(410, "deleted", "Resource has been deleted")
            if method == "DELETE"
            else (error(404, "notFound", "Not Found"))
        )
    match method:
        case "GET" if box.refuse_reads is not None:
            return error(box.refuse_reads, "backendError", "Backend Error")
        case "GET" if box.is_cancelled(event_id):
            return httpx.Response(200, json={"id": event_id, "status": "cancelled"})
        case "GET":
            occurrence = next((o for o in box.occurrences() if o.occurrence_id == event_id), None)
            shown = (
                occurrence_json(occurrence, box.address)
                if occurrence
                else event_json(event, box.address)
            )
            return httpx.Response(200, json=shown)
        case "PATCH":
            refused = patch_event(event, body)
            if refused is not None:
                return error(400, "invalid", refused)
            box.changes.append(CalendarChange("PATCH", event_id, body, notify))
            occurrence = next((o for o in box.occurrences() if o.occurrence_id == event_id), None)
            shown = (
                occurrence_json(occurrence, box.address)
                if occurrence
                else event_json(event, box.address)
            )
            return httpx.Response(200, json=shown)
        case "DELETE":
            box.events.remove(event)
            box.changes.append(CalendarChange("DELETE", event_id, {}, notify))
            return httpx.Response(204)
        case _:
            return error(404, "notFound", f"The fake has no {method} for an event.")


def free_busy(
    box: CalendarBox,
    calendar: Callable[[str], CalendarBox],
    others: dict[str, list[tuple[datetime, datetime]]],
    body: Json,
) -> httpx.Response:
    """Google's free/busy for the calendars `body` names: the account's own and those it lists
    from their `calendar(id)`, other people's from `others`, anyone else not found. A listed
    calendar that is `refused` answers with `errors` inside the 200, as Google gives a calendar
    it couldn't read while the others answer
    (https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query)."""
    low, high = parse_time(body["timeMin"]), parse_time(body["timeMax"])
    calendars: Json = {}
    for item in body.get("items", []):
        who = str(item["id"]).lower()
        listed = box.other(who)
        if listed is not None and listed.refused is not None:
            calendars[who] = {
                "errors": [{"domain": "global", "reason": "internalError"}],
                "busy": [],
            }
            continue
        if who == box.address or listed:
            times = [(e.start, e.end) for e in calendar(who).events]
        elif who in others:
            times = others[who]
        else:
            calendars[who] = {"errors": [{"domain": "global", "reason": "notFound"}], "busy": []}
            continue
        calendars[who] = {
            "busy": [
                {"start": start.isoformat(), "end": end.isoformat()}
                for start, end in sorted(times)
                if start < high and end > low
            ]
        }
    return httpx.Response(200, json={"calendars": calendars})


def error(status: int, reason: str, message: str) -> httpx.Response:
    body = {"error": {"code": status, "message": message, "errors": [{"reason": reason}]}}
    return httpx.Response(status, json=body)


def _occurrences(event: Event) -> list[Occurrence]:
    if event.every_week <= 1:
        return [Occurrence(event.event_id, event, event.start, event.end)]
    week = timedelta(weeks=1)
    found: list[Occurrence] = []
    for n in range(event.every_week):
        start = event.start + n * week
        instance = f"{event.event_id}_{start.astimezone(UTC):%Y%m%dT%H%M%SZ}"
        found.append(Occurrence(instance, event, start, event.end + n * week, original=start))
    return found


def _named(written: str) -> tuple[str, str]:
    """A name and an address as a test wrote them ("Name <address>", or just the address)."""
    name, address = parseaddr(written)
    return name, address or written
