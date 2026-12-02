"""Times in an email as the model reads them, on the user's clock: when a message was sent, and the
event an invitation's calendar part (iCalendar, RFC 5545: DTSTART and DTEND with their TZID, RRULE,
RECURRENCE-ID, SEQUENCE, METHOD) says, its next time when it repeats, and its zone's clock changes;
so no time is read off a Date header's zone or worked out from an invitation's prose
(issues 47 and 48 of 2026-11-03)."""

import zoneinfo
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from email.utils import parsedate_to_datetime

from dateutil.rrule import rrulestr

from atlas import time_zones
from atlas.integrations.windows_zones import iana_zone

# What the email is, by its calendar's METHOD; an invitation with a SEQUENCE above 0 is an update.
_KINDS = {
    "REQUEST": "invitation",
    "CANCEL": "cancellation",
    "REPLY": "reply",
    "COUNTER": "proposed new time",
}


def zone_of(zone: tzinfo | None) -> tzinfo:
    """The zone times are shown in: the user's, UTC while it is unknown."""
    return zone or UTC


def times_in(zone: tzinfo | None) -> str:
    """The zone's name, as a read giving times in it says: "Asia/Kolkata", "UTC"."""
    return time_zones.zone_key(zone_of(zone))


def date_shown(header: str, zone: tzinfo | None) -> str:
    """A message's Date header (RFC 5322, or Graph's ISO 8601 time) as an ISO 8601 time in
    `zone`, "2026-11-03T13:11:46+05:30"; the header as it is when it names no time."""
    moment = _moment(header)
    return moment.astimezone(zone_of(zone)).isoformat(timespec="seconds") if moment else header


def invitation_shown(calendar: str, zone: tzinfo | None, now: datetime) -> dict[str, object] | None:
    """The event an invitation's calendar part carries, as the model reads it: what the email is
    (an invitation, an updated invitation by its SEQUENCE, a cancellation, a reply), its title and
    times in `zone` (in the event's own zone too when that keeps another clock); for one that
    repeats, its rule, its first time and the next after `now`; the one time it changes when it
    changes one; and the clock changes of the zones its times are in. None when the part holds no
    event."""
    shown_in = zone_of(zone)
    event = _event(calendar, shown_in)
    if event is None or event.start is None:
        return None
    kind = _KINDS.get(event.method, event.method.lower() or "event")
    updated = kind == "invitation" and event.sequence > 0
    shown: dict[str, object] = {"kind": "updated invitation" if updated else kind}
    if event.sequence > 0:
        shown["sequence"] = event.sequence
    if event.status == "CANCELLED":
        shown["status"] = "cancelled"
    shown["title"] = event.title
    shown["times_in"] = times_in(zone)
    start = event.start
    if not isinstance(start, datetime):
        shown |= {"all_day": True, "start": start.isoformat()}
        if event.end is not None:
            shown["end"] = event.end.isoformat()
        return shown | ({"repeats": event.rule} if event.rule else {})
    end = event.end if isinstance(event.end, datetime) else None
    if start.tzinfo is None:
        shown |= {"start_as_written": start.isoformat()}
        if end is not None:
            shown["end_as_written"] = end.isoformat()
        shown["in_a_zone_atlas_cannot_read"] = event.written_zone
        return shown | ({"repeats": event.rule} if event.rule else {})
    own = start.tzinfo if event.own_zone else None
    if event.rule:
        shown["repeats"] = event.rule
        shown["first"] = _times(start, end, shown_in, own)
        if (upcoming := _next(event.rule, start, now)) is not None:
            following = upcoming + (end - start) if end else None
            shown["next"] = _times(upcoming, following, shown_in, own)
    else:
        shown |= _times(start, end, shown_in, own)
    if event.changes is not None:
        shown["changes_only_the_one_at"] = event.changes.astimezone(shown_in).isoformat()
    zones = [shown_in, *([own] if own is not None else [])]
    if facts := time_zones.clock_change_facts(zones, now):
        shown["clock_changes"] = facts
    return shown


@dataclass(frozen=True)
class _Event:
    method: str
    sequence: int
    status: str
    title: str
    start: date | None
    end: date | None
    # Whether its times were set in a named zone of their own (TZID), not UTC or the reader's.
    own_zone: bool
    # The TZID its times were set in when it names no zone Atlas knows ("" otherwise): its times
    # are then kept as written, with no zone.
    written_zone: str
    rule: str
    # The time, as first set, of the one occurrence this changes (RECURRENCE-ID).
    changes: datetime | None


def _times(
    start: datetime, end: datetime | None, zone: tzinfo, own: tzinfo | None
) -> dict[str, object]:
    times: dict[str, object] = {"start": start.astimezone(zone).isoformat()}
    if end is not None:
        times["end"] = end.astimezone(zone).isoformat()
    if own is not None and not time_zones.same_clock(own, zone, start):
        its: dict[str, object] = {"zone": time_zones.zone_key(own)}
        its |= {"start": start.astimezone(own).isoformat()}
        if end is not None:
            its["end"] = end.astimezone(own).isoformat()
        times["in_its_zone"] = its
    return times


def _next(rule: str, start: datetime, now: datetime) -> datetime | None:
    """When the event repeating by `rule` from `start` next starts after `now`, on its own zone's
    clock; None when it has ended or the rule can't be read."""
    wall = now.astimezone(start.tzinfo)
    # An UNTIL given as a day, not the UTC time RFC 5545 asks for beside a TZID, reads only on a
    # clock with no zone.
    for first, after in ((start, wall), (start.replace(tzinfo=None), wall.replace(tzinfo=None))):
        try:
            found = rrulestr(rule, dtstart=first).after(after)
        except (ValueError, TypeError):
            continue
        return found.replace(tzinfo=start.tzinfo) if found is not None else None
    return None


type _Property = tuple[str, dict[str, str], str]


def _event(calendar: str, reader: tzinfo) -> _Event | None:
    """The first VEVENT of an iCalendar text, with the calendar's METHOD, read by someone in
    `reader`."""
    properties = _properties(calendar)
    method = next((value for name, _, value in properties if name == "METHOD"), "")
    inside: list[_Property] | None = None
    for name, params, value in properties:
        if name == "BEGIN" and value.upper() == "VEVENT":
            inside = []
        elif name == "END" and value.upper() == "VEVENT" and inside is not None:
            return _read_event(method.upper(), inside, reader)
        elif inside is not None:
            inside.append((name, params, value))
    return None


def _read_event(method: str, properties: list[_Property], reader: tzinfo) -> _Event:
    found = {name: (params, value) for name, params, value in reversed(properties)}

    def moment(name: str) -> date | None:
        return _time(*found[name], reader) if name in found else None

    start = moment("DTSTART")
    end = moment("DTEND")
    if end is None and start is not None and "DURATION" in found:
        end = start + _duration(found["DURATION"][1])
    changes = moment("RECURRENCE-ID")
    sequence = found.get("SEQUENCE", ({}, "0"))[1].strip()
    tzid = found.get("DTSTART", ({}, ""))[0].get("TZID", "")
    known = bool(tzid) and _zone(tzid) is not None
    return _Event(
        method=method,
        sequence=int(sequence) if sequence.isdigit() else 0,
        status=found.get("STATUS", ({}, ""))[1].strip().upper(),
        title=_unescaped(found.get("SUMMARY", ({}, ""))[1]).strip(),
        start=start,
        end=end,
        own_zone=isinstance(start, datetime) and known,
        written_zone=tzid if tzid and not known else "",
        rule=found.get("RRULE", ({}, ""))[1].strip(),
        changes=changes if isinstance(changes, datetime) and changes.tzinfo else None,
    )


def _properties(calendar: str) -> list[_Property]:
    """Every content line, unfolded (a line starting with a space or tab goes on the one before),
    as its upper-cased name, its parameters and its value."""
    lines: list[str] = []
    for line in calendar.splitlines():
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        elif line:
            lines.append(line)
    properties: list[_Property] = []
    for line in lines:
        head, colon, value = _split_value(line)
        if not colon:
            continue
        name, *params = head.split(";")
        given = (param.split("=", 1) for param in params if "=" in param)
        properties.append((name.upper(), {k.upper(): v.strip('"') for k, v in given}, value))
    return properties


def _split_value(line: str) -> tuple[str, str, str]:
    """A content line's head and value: at the first colon outside a quoted parameter value."""
    quoted = False
    for at, character in enumerate(line):
        if character == '"':
            quoted = not quoted
        elif character == ":" and not quoted:
            return line[:at], ":", line[at + 1 :]
    return line, "", ""


def _time(params: dict[str, str], value: str, reader: tzinfo) -> date | None:
    """A DATE or DATE-TIME value: a day; a time in UTC (`Z`), in its TZID's zone, as written with
    no zone when its TZID names none Atlas knows, or, floating, on the clock of whoever reads it,
    `reader`."""
    digits = value.strip()
    try:
        if params.get("VALUE", "").upper() == "DATE" or len(digits) == 8:
            return datetime.strptime(digits[:8], "%Y%m%d").date()
        moment = datetime.strptime(digits.rstrip("Zz")[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        return None
    if digits.upper().endswith("Z"):
        return moment.replace(tzinfo=UTC)
    if named := params.get("TZID", ""):
        return moment.replace(tzinfo=_zone(named))
    return moment.replace(tzinfo=reader)


def _zone(name: str) -> tzinfo | None:
    """The zone a TZID names: an IANA name, a Windows one (Outlook's), or one ending in an IANA
    name (`/mozilla.org/20070129_1/America/New_York`); None for none of these."""
    for candidate in (name, *(name.split("/", i)[-1] for i in range(1, name.count("/") + 1))):
        if found := iana_zone(candidate.strip()):
            return zoneinfo.ZoneInfo(found)
    return None


def _duration(value: str) -> timedelta:
    """An iCalendar DURATION (`PT1H30M`, `P1D`, `P1W`); none when it can't be read."""
    amounts = {"W": 0, "D": 0, "H": 0, "M": 0, "S": 0}
    number = ""
    for character in value.strip().lstrip("+").upper():
        if character.isdigit():
            number += character
        elif character in amounts and number:
            amounts[character], number = int(number), ""
    return timedelta(
        weeks=amounts["W"],
        days=amounts["D"],
        hours=amounts["H"],
        minutes=amounts["M"],
        seconds=amounts["S"],
    )


def _unescaped(value: str) -> str:
    return (
        value.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def _moment(header: str) -> datetime | None:
    if not header.strip():
        return None
    try:
        moment = parsedate_to_datetime(header)
    except (TypeError, ValueError, IndexError):
        try:
            moment = datetime.fromisoformat(header.strip())
        except ValueError:
            return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
