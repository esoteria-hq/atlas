"""A provider's list of the timezones it takes, and the one on it that keeps the rep's clock: the
rep's own when listed, else one whose offsets from UTC match the rep's in winter and summer, from
the rep's part of the world first."""

import zoneinfo
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta


def listed_zone(
    zone: zoneinfo.ZoneInfo,
    listed: Sequence[str],
    now: datetime,
    *,
    means: Mapping[str, str] | None = None,
    or_at_its_offset_now: bool = False,
) -> str | None:
    """The name on `listed` that keeps `zone`'s clock all year (`now`'s); with
    `or_at_its_offset_now`, else one at the same offset `now`; None when none does. `means` gives
    the clock a listed name keeps where it isn't tzdata's own; a name this machine doesn't know is
    passed over."""
    if zone.key in listed:
        return zone.key
    region = zone.key.partition("/")[0] + "/"
    all_year = _offsets(zone, now.year)
    at_now = now.astimezone(zone).utcoffset()

    def keeps_its_clock(other: zoneinfo.ZoneInfo) -> bool:
        return _offsets(other, now.year) == all_year

    def at_its_offset_now(other: zoneinfo.ZoneInfo) -> bool:
        return now.astimezone(other).utcoffset() == at_now

    known = _known(listed, means or {})
    checks = (keeps_its_clock, at_its_offset_now) if or_at_its_offset_now else (keeps_its_clock,)
    for same in checks:
        matching = [name for name, other in known if same(other)]
        if matching:
            return next((name for name in matching if name.startswith(region)), matching[0])
    return None


def _known(listed: Sequence[str], means: Mapping[str, str]) -> list[tuple[str, zoneinfo.ZoneInfo]]:
    """Each listed zone with the clock it keeps, but any this machine doesn't know."""
    known: list[tuple[str, zoneinfo.ZoneInfo]] = []
    for name in listed:
        try:
            known.append((name, zoneinfo.ZoneInfo(means.get(name, name))))
        except zoneinfo.ZoneInfoNotFoundError:
            continue
    return known


def _offsets(zone: zoneinfo.ZoneInfo, year: int) -> tuple[timedelta | None, ...]:
    """The zone's offsets from UTC in mid-January and mid-July of `year`."""
    return tuple(datetime(year, month, 15, 12, tzinfo=zone).utcoffset() for month in (1, 7))
