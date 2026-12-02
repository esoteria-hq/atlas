"""Time zone names as Atlas keeps them: the current IANA name of a place, whatever older name a
computer still calls it by (Macs and Chrome say Asia/Calcutta for Asia/Kolkata), read from the
zone data Atlas carries (the tzdata package) rather than whatever the server has installed; a
moment's time of day in its own zone as the user reads it (7:00 am), and a meeting's time as a
card names it; and whether two zones keep the same clock, and when a zone's clock last changed and
next will."""

import functools
import importlib.resources
import re
import zoneinfo
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta, tzinfo

# Letter-led parts of letters, digits and _+-, at most three: no dots, so no path can be named.
_SHAPE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z][A-Za-z0-9_+-]*){0,2}")
# Names on the system's zone list that name no place: `localtime` is the server's own zone and
# `Factory` means "not set".
_NOT_A_PLACE = frozenset({"localtime", "Factory", "posixrules"})
# Old names tzdata links to a neighbour keeping the same clock rather than to the place renamed:
# Pacific/Truk is Chuuk, in Micronesia, not Port Moresby. Chrome still says the first four.
_RENAMED = {
    "Africa/Asmera": "Africa/Asmara",
    "Pacific/Ponape": "Pacific/Pohnpei",
    "Pacific/Truk": "Pacific/Chuuk",
    "America/Coral_Harbour": "America/Atikokan",
    "Pacific/Yap": "Pacific/Chuuk",
    "Africa/Timbuktu": "Africa/Bamako",
    "Atlantic/Jan_Mayen": "Arctic/Longyearbyen",
    "Iceland": "Atlantic/Reykjavik",
}


def current_name(name: str) -> str | None:
    """`name` as its zone's current name, such as Asia/Kolkata for Asia/Calcutta; None when it
    names no zone. A place's own name is kept even where tzdata files it under a neighbour's
    clock (Europe/Oslo stays Europe/Oslo)."""
    if not _SHAPE.fullmatch(name) or name not in _known():
        return None
    if name in _places():
        return name
    renamed = _RENAMED.get(name) or _links().get(name)
    return renamed if renamed in _places() else name


def time_of_day(moment: datetime) -> str:
    """The moment's time of day in its own zone, as the rep reads it: "7:00 am", "12:30 pm"."""
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"


def time_label(start: datetime, end: datetime, zone: tzinfo) -> str:
    """Like "Tue, Oct 13, 10:00 am to 10:30 am EDT", on the rep's clock with its zone named."""
    first, last = start.astimezone(zone), end.astimezone(zone)
    return f"{first:%a, %b} {first.day}, {time_of_day(first)} to {time_of_day(last)} {first:%Z}"


def event_time(moment: datetime, zone: tzinfo, other: str | None = None) -> str:
    """Like "Tue Oct 13, 3:00 PM EDT" in the user's timezone, with the time in `other` beside it
    when given: "Mon Oct 12, 9:15 AM EDT (6:15 AM PDT)"."""
    local = moment.astimezone(zone)
    day = f"{local:%a %b} {local.day}, "
    if other is None:
        return day + _clock(local)
    return f"{day}{_clock(local)} ({_clock(moment.astimezone(zoneinfo.ZoneInfo(other)))})"


def _clock(local: datetime) -> str:
    """The time and its zone's abbreviation, like 3:00 PM EDT; the offset (UTC+05:30) for a zone
    with none."""
    named = local.strftime("%Z")
    if not named[:1].isalpha():
        offset = local.strftime("%z")
        named = f"UTC{offset[:3]}:{offset[3:]}"
    return f"{local:%I}".lstrip("0") + f":{local:%M %p} {named}"


def same_clock(one: tzinfo, other: tzinfo, moment: datetime) -> bool:
    """Whether two zones keep the same clock at `moment` and through its year (its winter and
    summer): America/Detroit keeps America/New_York's, America/Los_Angeles doesn't."""
    year = moment.astimezone(UTC).year
    moments = [moment, *(datetime(year, month, 1, tzinfo=UTC) for month in (1, 7))]
    return all(m.astimezone(one).utcoffset() == m.astimezone(other).utcoffset() for m in moments)


# How far either side of a moment its zone's clock changes are looked for.
_CHANGES_WITHIN = timedelta(days=370)


def clock_changes(zone: tzinfo, moment: datetime) -> tuple[datetime | None, datetime | None]:
    """The last moment at or before `moment` that `zone`'s clock changed (summer time began or
    ended) and the next after it, each the first minute on the new clock, in `zone`; None where
    the zone keeps one clock through the year either side."""
    whole = moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    start, end = whole - _CHANGES_WITHIN, whole + _CHANGES_WITHIN
    changes: list[datetime] = []
    day = start
    while day < end:
        following = day + timedelta(days=1)
        if day.astimezone(zone).utcoffset() != following.astimezone(zone).utcoffset():
            changes.append(_changed_at(zone, day, following))
        day = following
    last = max((at for at in changes if at <= moment), default=None)
    upcoming = min((at for at in changes if at > moment), default=None)
    return last, upcoming


def clock_change_facts(zones: Iterable[tzinfo], now: datetime) -> list[dict[str, object]]:
    """For each of `zones` whose clock changes (summer time), once each, its offset now and the
    day it last changed and next will, with the offset before and after, as the model reads them:
    dated facts, so whether a change is past or to come is never worked out from what the model
    remembers (`{"zone": "America/New_York", "now": "UTC-05:00 (EST)", "last_change": {"on":
    "Sunday 2026-11-01", "was": "UTC-04:00 (EDT)"}, "next_change": {...}}`)."""
    facts: list[dict[str, object]] = []
    for key in dict.fromkeys(zone_key(zone) for zone in zones):
        zone = zoneinfo.ZoneInfo(key) if key != "UTC" else UTC
        last, upcoming = clock_changes(zone, now)
        if last is None and upcoming is None:
            continue
        entry: dict[str, object] = {"zone": key, "now": _offset(now.astimezone(zone))}
        if last is not None:
            before = (last.astimezone(UTC) - timedelta(minutes=1)).astimezone(zone)
            entry["last_change"] = {"on": _weekday_date(last), "was": _offset(before)}
        if upcoming is not None:
            entry["next_change"] = {"on": _weekday_date(upcoming), "to": _offset(upcoming)}
        facts.append(entry)
    return facts


def zone_key(zone: tzinfo) -> str:
    """A zone's IANA name, "UTC" for UTC itself."""
    return getattr(zone, "key", None) or str(zone)


def _offset(local: datetime) -> str:
    """A moment's offset from UTC, with its zone's abbreviation when it has one: "UTC-05:00
    (EST)"."""
    offset = local.strftime("%z")
    named = local.strftime("%Z")
    shown = f"UTC{offset[:3]}:{offset[3:]}"
    return f"{shown} ({named})" if named[:1].isalpha() and named != "UTC" else shown


def _weekday_date(local: datetime) -> str:
    return f"{local:%A} {local.date().isoformat()}"


def _changed_at(zone: tzinfo, before: datetime, after: datetime) -> datetime:
    """The first minute on `zone`'s new clock between `before` and `after`, which keep different
    ones."""
    while after - before > timedelta(minutes=1):
        middle = before + timedelta(minutes=(after - before) // timedelta(minutes=2))
        if middle.astimezone(zone).utcoffset() == before.astimezone(zone).utcoffset():
            before = middle
        else:
            after = middle
    return after.astimezone(zone)


@functools.cache
def _known() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones()) - _NOT_A_PLACE


@functools.cache
def _places() -> frozenset[str]:
    """The zones tzdata names a place by today: each country's zones in zone.tab."""
    table = _tzdata("zone.tab")
    return frozenset(
        line.split("\t")[2] for line in table.splitlines() if line and not line.startswith("#")
    )


def country(name: str) -> str | None:
    """The country (its ISO 3166 code, "US") whose zone `name` is, by tzdata's zone.tab; None for a
    zone of no country (UTC) or no zone."""
    current = current_name(name)
    return _countries().get(current) if current else None


@functools.cache
def _countries() -> dict[str, str]:
    table = _tzdata("zone.tab")
    return {
        parts[2]: parts[0]
        for parts in (line.split("\t") for line in table.splitlines())
        if len(parts) >= 3 and not parts[0].startswith("#")
    }


@functools.cache
def _links() -> dict[str, str]:
    """Each old or other name for a zone, with the zone's name (tzdata's `L target alias` lines)."""
    links: dict[str, str] = {}
    for line in _tzdata("tzdata.zi").splitlines():
        if line.startswith("L "):
            _, target, alias = line.split()
            links[alias] = target
    return links


def _tzdata(file: str) -> str:
    return importlib.resources.files("tzdata.zoneinfo").joinpath(file).read_text()
