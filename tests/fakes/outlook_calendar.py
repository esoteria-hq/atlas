"""The pretend Outlook calendar over Graph: an account's events (a repeating one's occurrences each
moved or cancelled on its own, every change numbered for delta links) and how Graph serves them:
the calendar view of a window, a page at a time with next links; its changes through calendar
view delta links (`calendar.forget_delta()` makes old ones 410); one event; free/busy (refused
past 20 schedules or 62 days, as Graph's is); and the engine's own changes (create, update,
cancel, delete, answers), recorded in `calendar.changes`, cancel refused to anyone but the
organizer, as Graph's is.

    calendar.add(OutlookEvent("ev-1", "Pricing call", start, end,
                              attendees=[("Nina Gray <nina@lumen.io>", "accepted")]))
    calendar.add(OutlookEvent("ev-2", "Weekly", start, end, every_week=4))
    calendar.move("ev-2_20261008T150000Z", new_start, new_end)
    calendar.cancel("ev-1")

An attendee or the organizer may be written "Name <address>"; responses are Graph's words
(accepted, declined, tentativelyAccepted, none, notResponded, organizer). An event given a
`zone` names it as Graph's `originalStartTimeZone` (a Windows name, "Pacific Standard Time", as
Outlook sets it), and a calendar given `working_hours` (Graph's workingHours) has getSchedule show
them for the account's own schedule. A delta round lists what changed in its window since the
round before; a cancelled event comes as Graph gives a deleted one (its id
under `@removed`)."""

import base64
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from tests.fakes import graph_properties

type Json = dict[str, Any]
# Someone's times as getSchedule shows them: from, to, and Graph's status word.
type Spans = list[tuple[datetime, datetime, str]]

_GRAPH = "https://graph.microsoft.com/v1.0"
# The answer each of Graph's invite actions leaves on the event.
_ANSWERED = {
    "accept": "accepted",
    "decline": "declined",
    "tentativelyAccept": "tentativelyAccepted",
}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass
class OutlookEvent:
    event_id: str
    subject: str
    start: datetime
    end: datetime
    attendees: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    organizer: str = ""
    location: str = ""
    join_url: str = ""
    # How many times it happens, a week apart; more than once makes it a series.
    every_week: int = 1
    # The iCalendar UID of a meeting invited from outside Exchange (Google's iCalUID): Graph's
    # iCalUId holds it, as Exchange keeps it in the meeting's global object id; "" for a meeting
    # made in Exchange, whose own global object id is the UID.
    ical_uid: str = ""
    # The zone its times were set in, as Graph's originalStartTimeZone names it; "" for none.
    zone: str = ""
    # Its body's text; Graph lists the first 255 characters of it as bodyPreview.
    description: str = ""


@dataclass(frozen=True)
class Occurrence:
    """An event, or one occurrence of a series, as the calendar holds it now."""

    occurrence_id: str
    event: OutlookEvent
    start: datetime
    end: datetime
    # The occurrence's original start, for one of a series.
    original: datetime | None = None
    cancelled: bool = False


class OutlookCalendar:
    """One account's calendar: its events, each change the engine made as (how, event id, body)
    (POST, PATCH, DELETE, cancel, accept, decline or tentativelyAccept), and the moves and
    cancellations a test made, each numbered in order for delta links."""

    def __init__(self) -> None:
        self.events: list[OutlookEvent] = []
        self.changes: list[tuple[str, str, Json]] = []
        # Delta links handed out before the last `forget_delta` are gone.
        self.delta_era = 0
        self.serial = 0
        self._changed: dict[str, int] = {}
        self._moved: dict[str, tuple[datetime, datetime]] = {}
        self._cancelled: set[str] = set()
        # The account's working hours as getSchedule gives them (Graph's workingHours); None
        # leaves them out.
        self.working_hours: Json | None = None

    def add(self, *events: OutlookEvent) -> None:
        self.events.extend(events)
        for event in events:
            for occurrence in _occurrences(event):
                self._change(occurrence.occurrence_id)

    def find(self, event_id: str) -> OutlookEvent | None:
        return next((e for e in self.events if e.event_id == event_id), None)

    def move(self, occurrence_id: str, start: datetime, end: datetime) -> None:
        self._moved[occurrence_id] = (start, end)
        self._change(occurrence_id)

    def cancel(self, occurrence_id: str) -> None:
        self._cancelled.add(occurrence_id)
        self._change(occurrence_id)

    def forget_delta(self) -> None:
        """Graph no longer honours the delta links handed out so far."""
        self.delta_era += 1

    def occurrences(self) -> list[Occurrence]:
        found: list[Occurrence] = []
        for event in self.events:
            for occurrence in _occurrences(event):
                key = occurrence.occurrence_id
                start, end = self._moved.get(key, (occurrence.start, occurrence.end))
                found.append(
                    replace(occurrence, start=start, end=end, cancelled=key in self._cancelled)
                )
        return found

    def changed(self, occurrence_id: str) -> int:
        return self._changed.get(occurrence_id, 0)

    def _change(self, occurrence_id: str) -> None:
        self.serial += 1
        self._changed[occurrence_id] = self.serial


def answer(
    box: OutlookCalendar,
    request: httpx.Request,
    body: Json | None,
    address: str,
    *,
    new_id: Callable[[], str],
    busy: Callable[[str], Spans | None],
) -> httpx.Response | None:
    """Graph's answer to a calendar request for `request`'s path (after /v1.0); None for any
    other. `new_id` names a created event; `busy` is someone's busy times (None: hidden)."""
    path, method = request.url.path.removeprefix("/v1.0"), request.method
    if path == "/me/calendarView" and method == "GET":
        return _view(box, request.url.params, address)
    if path == "/me/calendarView/delta" and method == "GET":
        return _delta(box, request, address)
    if path == "/me/calendar/getSchedule" and method == "POST":
        return _schedule(body or {}, busy, box.working_hours, address)
    if path == "/me/events" and method == "GET":
        asked = graph_properties.wanted(request.url.params.get("$filter", ""))
        if asked is None:
            return None
        made = [
            event_json(event, address)
            for how, event_id, made_with in box.changes
            if how == "POST"
            and graph_properties.properties_of(made_with).get(asked[0]) == asked[1]
            and (event := box.find(event_id)) is not None
        ]
        return httpx.Response(200, json={"value": made})
    if path == "/me/events" and method == "POST":
        # The same transactionId again is the event it made the first time, as Graph keeps it.
        transaction = (body or {}).get("transactionId")
        made = transaction and next(
            (
                box.find(change[1])
                for change in box.changes
                if change[0] == "POST" and change[2].get("transactionId") == transaction
            ),
            None,
        )
        if made:
            return httpx.Response(201, json=event_json(made, address))
        created = OutlookEvent(new_id(), "", _EPOCH, _EPOCH, organizer=address)
        patch_event(created, body or {})
        box.events.append(created)
        box.changes.append(("POST", created.event_id, body or {}))
        return httpx.Response(201, json=event_json(created, address))
    if not path.startswith("/me/events/"):
        return None
    event_id, _, action = path.removeprefix("/me/events/").partition("/")
    found = box.find(event_id)
    if found is None:
        return _error(404, "ErrorItemNotFound", "The specified object was not found.")
    match method, action:
        case "GET", "":
            return httpx.Response(200, json=event_json(found, address))
        case "PATCH", "":
            patch_event(found, body or {})
            box.changes.append(("PATCH", event_id, body or {}))
            return httpx.Response(200, json=event_json(found, address))
        case "DELETE", "":
            box.events.remove(found)
            box.changes.append(("DELETE", event_id, {}))
            return httpx.Response(204)
        case "POST", "cancel" if _named(found.organizer)[1].lower() != address:
            # Graph: "An attendee calling this action gets an error (HTTP 400 Bad Request)"
            # (learn.microsoft.com/en-us/graph/api/event-cancel).
            return _error(400, "ErrorInvalidRequest", "You need to be an organizer to cancel.")
        case "POST", "cancel":
            box.events.remove(found)
            box.changes.append(("cancel", event_id, body or {}))
            return httpx.Response(202)
        case "POST", "accept" | "decline" | "tentativelyAccept":
            box.changes.append((action, event_id, body or {}))
            # The calendar now holds the account's answer, as Graph's responseStatus gives it.
            answered = _ANSWERED[action]
            others = [(w, r) for w, r in found.attendees if _named(w)[1].lower() != address]
            found.attendees = [*others, (address, answered)]
            return httpx.Response(202)
        case _:
            return None


def is_view(url: httpx.URL) -> bool:
    """Whether `url` lists the calendar view of a window from its start (not a next page)."""
    return url.path == "/v1.0/me/calendarView" and "$skip" not in url.params


def window(url: httpx.URL) -> tuple[datetime, datetime]:
    """The window a calendar view lists, from when to before when."""
    return moment(url.params["startDateTime"]), moment(url.params["endDateTime"])


@dataclass(frozen=True)
class _Round:
    """Where a calendar view delta link or next link stands: the calendar's delta era it was
    handed out in, its window, the change it was synced to, the change this round goes up to
    (None: the newest), and how many it gave."""

    era: int
    start: str
    end: str
    synced: int
    upto: int | None = None
    skip: int = 0


def _view(box: OutlookCalendar, params: httpx.QueryParams, address: str) -> httpx.Response:
    low, high = moment(params["startDateTime"]), moment(params["endDateTime"])
    found = sorted(
        (o for o in box.occurrences() if not o.cancelled and o.start < high and o.end > low),
        key=lambda o: o.start,
    )
    top, skip = int(params.get("$top", "10")), int(params.get("$skip", "0"))
    select = params.get("$select", "")
    page: Json = {
        "value": [_selected(occurrence_json(o, address), select) for o in found[skip:][:top]]
    }
    if skip + top < len(found):
        query = urlencode({**dict(params), "$skip": str(skip + top)})
        page["@odata.nextLink"] = f"{_GRAPH}/me/calendarView?{query}"
    return httpx.Response(200, json=page)


def _delta(box: OutlookCalendar, request: httpx.Request, address: str) -> httpx.Response:
    params = request.url.params
    token = params.get("$deltatoken") or params.get("$skiptoken")
    if token is None:
        start, end = params["startDateTime"], params["endDateTime"]
        step = _Round(box.delta_era, start, end, synced=0)
    else:
        step = _Round(**json.loads(base64.urlsafe_b64decode(token)))
        if step.era != box.delta_era:
            return _error(410, "syncStateNotFound", "The sync state is no longer available.")
    upto = step.upto if step.upto is not None else box.serial
    low, high = moment(step.start), moment(step.end)
    changed = sorted(
        (o for o in box.occurrences() if step.synced < box.changed(o.occurrence_id) <= upto),
        key=lambda o: box.changed(o.occurrence_id),
    )
    if step.synced == 0:
        changed = [o for o in changed if not o.cancelled and o.start < high and o.end > low]
    prefer = request.headers.get("prefer", "")
    size = int(prefer.partition("odata.maxpagesize=")[2].partition(",")[0] or "10")
    given = changed[step.skip :][:size]
    page: Json = {"value": [_delta_json(o, address, low, high) for o in given]}
    if step.skip + size < len(changed):
        page["@odata.nextLink"] = _link(replace(step, upto=upto, skip=step.skip + size), "skip")
    else:
        page["@odata.deltaLink"] = _link(replace(step, synced=upto, upto=None, skip=0), "delta")
    return httpx.Response(200, json=page)


def _delta_json(occurrence: Occurrence, address: str, low: datetime, high: datetime) -> Json:
    """A changed occurrence as a delta round gives it: removed when cancelled or moved out of the
    round's window."""
    if occurrence.cancelled or not (occurrence.start < high and occurrence.end > low):
        return {"id": occurrence.occurrence_id, "@removed": {"reason": "deleted"}}
    return occurrence_json(occurrence, address)


def occurrence_json(occurrence: Occurrence, address: str) -> Json:
    """An event or one occurrence of a series, as the calendar view lists it."""
    shown = replace(
        occurrence.event,
        event_id=occurrence.occurrence_id,
        start=occurrence.start,
        end=occurrence.end,
    )
    found = event_json(shown, address)
    found["iCalUId"] = graph_ical_uid(occurrence.event, occurrence.original)
    if occurrence.original is not None:
        moved = occurrence.start != occurrence.original
        found |= {
            "type": "exception" if moved else "occurrence",
            "seriesMasterId": occurrence.event.event_id,
            "originalStart": occurrence.original.astimezone(UTC).isoformat(),
        }
    return found


# The class id every Exchange global object id starts with, and how it holds a UID from outside.
_GLOBAL_OBJECT_ID = bytes.fromhex("040000008200E00074C5B7101A82E008")
_VCAL_UID = b"vCal-Uid\x01\x00\x00\x00"


def graph_ical_uid(event: OutlookEvent, original: datetime | None) -> str:
    """Graph's iCalUId for the event, or one occurrence of its series: the hex of its global
    object id (MS-OXOCAL PidLidGlobalObjectId), the occurrence's original date in its year, month
    and day bytes, and the UID it was invited with after "vCal-Uid" (else the event's own id)."""
    data = (
        _VCAL_UID + event.ical_uid.encode() + b"\x00" if event.ical_uid else event.event_id.encode()
    )
    day = b"\x00\x00\x00\x00"
    if original is not None:
        when = original.astimezone(UTC)
        day = when.year.to_bytes(2, "big") + bytes([when.month, when.day])
    made = (0x01DC000000000000).to_bytes(8, "little")
    raw = _GLOBAL_OBJECT_ID + day + made + bytes(8) + len(data).to_bytes(4, "little") + data
    return raw.hex().upper()


def event_json(event: OutlookEvent, address: str) -> Json:
    def person(written: str) -> Json:
        name, email = _named(written)
        return {"emailAddress": {"address": email, "name": name or email}}

    own = next((r for w, r in event.attendees if _named(w)[1].lower() == address), "none")
    organizes = _named(event.organizer)[1].lower() == address
    return {
        "id": event.event_id,
        "subject": event.subject,
        "type": "singleInstance",
        "start": _graph_time(event.start),
        "end": _graph_time(event.end),
        "isAllDay": False,
        "isCancelled": False,
        "location": {"displayName": event.location},
        "bodyPreview": event.description[:255],
        "organizer": person(event.organizer),
        "isOrganizer": organizes,
        "responseStatus": {"response": "organizer" if organizes else own},
        "attendees": [
            {**person(written), "type": "required", "status": {"response": response}}
            for written, response in event.attendees
        ],
        "onlineMeeting": {"joinUrl": event.join_url} if event.join_url else None,
        "webLink": f"https://outlook.office365.com/owa/?itemid={event.event_id}&path=/calendar/item",
        **({"originalStartTimeZone": event.zone} if event.zone else {}),
    }


def patch_event(event: OutlookEvent, body: Json) -> None:
    if "subject" in body:
        event.subject = body["subject"]
    if "start" in body:
        event.start = _named_moment(body["start"])
    if "end" in body:
        event.end = _named_moment(body["end"])
    if "location" in body:
        event.location = body["location"].get("displayName", "")
    if "attendees" in body:
        event.attendees = [(a["emailAddress"]["address"], "none") for a in body["attendees"]]
    if body.get("isOnlineMeeting"):
        event.join_url = f"https://teams.microsoft.com/l/meetup-join/{event.event_id}"


def _named_moment(when: Json) -> datetime:
    """A dateTimeTimeZone as Graph reads it: the clock `dateTime` shows in `timeZone`."""
    name = str(when.get("timeZone", "UTC"))
    if name == "UTC":
        return moment(when["dateTime"])
    return datetime.fromisoformat(when["dateTime"]).replace(tzinfo=ZoneInfo(name))


def moment(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _schedule(
    body: Json, busy: Callable[[str], Spans | None], working_hours: Json | None, address: str
) -> httpx.Response:
    low = moment(body["startTime"]["dateTime"])
    high = moment(body["endTime"]["dateTime"])
    # Graph answers "up to 20 entities at once" for a period that "must be less than 62 days"
    # (learn.microsoft.com/graph/outlook-get-free-busy-schedule).
    if len(body.get("schedules", [])) > 20:
        return _error(400, "ErrorInvalidParameter", "Too many schedules: 20 at most.")
    if high - low >= timedelta(days=62):
        return _error(400, "ErrorInvalidParameter", "The period must be less than 62 days.")
    schedules: list[Json] = []
    for who in body.get("schedules", []):
        spans = busy(who.lower())
        if spans is None:
            schedules.append({"scheduleId": who, "error": {"message": "Not visible"}})
            continue
        items = [
            {"status": status, "start": _graph_time(a), "end": _graph_time(b)}
            for a, b, status in sorted(spans)
            if a < high and b > low
        ]
        hours = {"workingHours": working_hours} if working_hours and who.lower() == address else {}
        schedules.append({"scheduleId": who, "scheduleItems": items, **hours})
    return httpx.Response(200, json={"value": schedules})


def _occurrences(event: OutlookEvent) -> list[Occurrence]:
    if event.every_week <= 1:
        return [Occurrence(event.event_id, event, event.start, event.end)]
    week = timedelta(weeks=1)
    found: list[Occurrence] = []
    for n in range(event.every_week):
        start = event.start + n * week
        occurrence_id = f"{event.event_id}_{start.astimezone(UTC):%Y%m%dT%H%M%SZ}"
        found.append(Occurrence(occurrence_id, event, start, event.end + n * week, start))
    return found


def _selected(event: Json, select: str) -> Json:
    if not select:
        return event
    fields = {"id", *select.split(",")}
    return {k: v for k, v in event.items() if k in fields}


def _link(step: _Round, kind: str) -> str:
    token = base64.urlsafe_b64encode(json.dumps(asdict(step)).encode()).decode()
    return f"{_GRAPH}/me/calendarView/delta?${kind}token={token}"


def _graph_time(when: datetime) -> Json:
    return {"dateTime": when.astimezone(UTC).replace(tzinfo=None).isoformat(), "timeZone": "UTC"}


def _named(written: str) -> tuple[str, str]:
    name, email = parseaddr(written)
    return name, email or written


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})
