"""Calendars in any connection, whatever its provider: events, free/busy, one event, and a change
as Atlas describes it (an approval card's payload, or one made at once because it reaches
nobody). Tools and approvals call these; each goes to the connection's calendar client (Google
Calendar or Outlook)."""

from datetime import UTC, datetime
from typing import Literal, cast

from atlas.connections.clients import Calendar, needed
from atlas.connections.reach import Reach
from atlas.integrations.calendar_types import BusyTimes, CalendarEvent, EventFields, EventListing
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import JsonObject


async def events(reach: Reach, *, start: datetime, end: datetime) -> EventListing:
    """The events between `start` and `end` on the rep's own calendars, soonest first, up to 250
    a calendar, naming any that failed in `problems`. Raises ProviderError."""
    return await _calendar(reach).events(reach, start=start, end=end)


async def event(reach: Reach, calendar_id: str, event_id: str) -> CalendarEvent:
    return await _calendar(reach).event(reach, calendar_id, event_id)


async def busy(reach: Reach, guests: list[str], *, start: datetime, end: datetime) -> BusyTimes:
    """The rep's busy times across their calendars, each guest's (None for one the rep can't
    see), and the rep's calendars that couldn't say, named. Raises ProviderError."""
    return await _calendar(reach).busy(reach, guests, start=start, end=end)


async def change_calendar(
    reach: Reach, payload: JsonObject, *, notify: bool, stamp: str | None = None
) -> str:
    """Do the change; the event's id. `notify` tells the guests (Google's sendUpdates; Outlook
    always tells an event's guests, and a change that would is never made without the rep's
    approval). An update sends only the fields `payload["changed"]` names, so the guests' answers
    are kept. A new event carries `stamp`, its card's id, so making it again makes no second one
    and `find_created` finds it. Raises ProviderError."""
    calendar = _calendar(reach)
    calendar_id, event_id = payload["calendar_id"], payload["event_id"]
    match payload["action"]:
        case "create":
            fields = _fields(payload, payload.get("changed", []) + ["attendees"])
            return await calendar.create(reach, calendar_id, fields, notify=notify, stamp=stamp)
        case "update":
            fields = _fields(payload, payload.get("changed", []))
            return await calendar.update(reach, calendar_id, event_id, fields, notify=notify)
        case "cancel":
            attendees = [str(a) for a in payload.get("attendees", [])]
            return await calendar.cancel(
                reach, calendar_id, event_id, notify=notify, attendees=attendees
            )
        case _:
            response = payload["response"]
            return await calendar.respond(reach, calendar_id, event_id, response)


async def find_created(reach: Reach, calendar_id: str, stamp: str) -> str | None:
    """The id of the event `change_calendar` made with `stamp`; None when there is none. Raises
    ProviderError."""
    return await _calendar(reach).find_created(reach, calendar_id, stamp)


# What reading a meeting back says of an update, cancel or answer `change_calendar` was asked to
# make: `applied`, it reads as the card asked; `off_calendar`, it is gone, which is what a cancel
# or a decline asked (Outlook usually takes a declined meeting off the calendar); `not_applied`,
# what the change touches still reads as it stood before the card's first try; `changed_since`,
# anything else (someone changed it another way, or it is gone after an update or an accept), so
# Atlas can't tell whether the card's change went and must not make it again over theirs.
type ReadBack = Literal["applied", "off_calendar", "not_applied", "changed_since"]
# A meeting as `read_back` compares it, by field: plain JSON, kept with a card's try.
type Snapshot = dict[str, object]


async def as_it_stands(reach: Reach, payload: JsonObject) -> Snapshot | None:
    """The meeting an update, cancel or answer changes, as it stands now, as `read_back` compares
    it; None when it is gone (deleted, or cancelled: Google and Graph read a cancelled event as
    not found, and Google may answer 410 for a deleted one). Raises ProviderError when the
    calendar can't say."""
    try:
        now = await event(reach, str(payload["calendar_id"]), str(payload["event_id"]))
    except ProviderError as error:
        if error.kind != "not_found" and error.status != 410:
            raise
        return None
    return {
        "title": _words(now.title),
        "start": _moment(now.start),
        "end": _moment(now.end),
        "location": _words(now.location),
        "description": _words(now.description),
        "attendees": _guests([a.email for a in now.attendees], reach.account),
        "response": now.response,
    }


async def read_back(reach: Reach, payload: JsonObject, before: Snapshot | None) -> ReadBack:
    """What the meeting, read back now, says of the update, cancel or answer the payload asks,
    against `before`, the meeting as it stood before the card's first try (`as_it_stands`; None
    when Atlas couldn't read it then, so anything but the change as asked is `changed_since`).
    Each change is the same however many times it is made, so the meeting tells whether it was.
    Raises ProviderError when the calendar can't say."""
    now = await as_it_stands(reach, payload)
    action = payload["action"]
    declines = (action == "cancel" and bool(payload.get("declines"))) or (
        action == "respond" and payload["response"] == "declined"
    )
    if now is None:
        return "off_calendar" if action == "cancel" or declines else "changed_since"
    touched = _touched(payload, now)
    match action:
        case "cancel" if not declines:
            asked_for = False
        case "cancel" | "respond":
            asked_for = now["response"] == ("declined" if declines else payload["response"])
        case _:
            asked_for = all(_reads_as(now, name, payload, reach.account) for name in touched)
    if asked_for:
        return "applied"
    if before is not None and all(now[name] == before.get(name) for name in touched):
        return "not_applied"
    return "changed_since"


def _touched(payload: JsonObject, now: Snapshot) -> list[str]:
    """What the change makes different: an update its changed fields, an answer or a decline the
    user's answer, a cancel the whole meeting."""
    match payload["action"]:
        case "update":
            return [str(name) for name in payload.get("changed", [])]
        case "cancel" if not payload.get("declines"):
            return list(now)
        case _:
            return ["response"]


def _reads_as(now: Snapshot, name: str, payload: JsonObject, account: str) -> bool:
    """Whether the meeting's field `name` reads as the update asks."""
    asked = payload.get(name)
    match name:
        case "start" | "end":
            return now[name] == _moment(datetime.fromisoformat(str(asked)))
        case "attendees":
            emails = [str(each) for each in cast(list[object], asked or [])]
            return now[name] == _guests(emails, account)
        case "description":
            # Outlook gives only the start of an event's notes: what it gives must begin them.
            read, wanted = str(now[name]), _words(str(asked or ""))
            return read == wanted or bool(read) and wanted.startswith(read)
        case _:
            return now.get(name) == _words(str(asked or ""))


def _moment(moment: datetime) -> str:
    """A time as one moment, whatever zone it was written in; a time with none is UTC."""
    aware = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat()


def _guests(emails: list[str], account: str) -> list[str]:
    """A meeting's guests without the user, who may be listed among them or not, as the provider
    keeps them."""
    return sorted({email.lower() for email in emails} - {account.lower()})


def _words(text: str) -> str:
    return " ".join(text.split())


def _fields(payload: JsonObject, changed: list[str]) -> EventFields:
    def given(name: str) -> object:
        return payload.get(name) if name in changed else None

    def text(name: str) -> str | None:
        value = given(name)
        return value if isinstance(value, str) else None

    attendees = given("attendees")
    start, end = text("start"), text("end")
    return EventFields(
        title=text("title"),
        start=datetime.fromisoformat(start) if start else None,
        end=datetime.fromisoformat(end) if end else None,
        attendees=[str(a) for a in cast(list[object], attendees)]
        if isinstance(attendees, list)
        else None,
        location=text("location"),
        description=text("description"),
        add_meet=payload.get("add_meet") is True and payload["action"] == "create",
    )


def _calendar(reach: Reach) -> Calendar:
    return needed(reach.clients.calendar, reach)
