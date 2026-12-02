"""Validated routine schedules: the zone a routine's clock keeps, a schedule's shorthand as its
cron, its next run (skipping missing DST times and running repeated wall times once), when a
flexible routine's run starts around it, and a one-off's local time as its moment."""

import hashlib
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from croniter import croniter

from atlas import config, time_zones
from atlas.store.routines import Routine

# The shorthands a schedule may be written in, as the five-field cron each one means.
_SHORTHANDS = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@weekly": "0 0 * * 0"}
_EVERY = re.compile(r"@every\s+(\d+)\s*([mhd])", re.IGNORECASE)


def clock_zone(named: str | None) -> str:
    """The zone a routine keeps: the one the rep named, by its current name, else the rep's time
    zone, UTC while that is unknown. ValueError for a name of no zone."""
    if named is None:
        zone = config.rep_timezone()
        return zone.key if zone else "UTC"
    current = time_zones.current_name(named)
    if current is None:
        raise ValueError(f"{named!r} isn't a time zone; name one such as America/New_York.")
    return current


def cron_of(schedule: str) -> str:
    """The five-field cron a schedule means: itself, or the cron of a shorthand (@hourly, @daily,
    @weekly, "@every 2h"; an "@every" only of minutes that divide an hour, hours that divide a
    day, or "1d"). ValueError for an "@every" no cron can keep."""
    written = " ".join(schedule.split())
    if written.lower() in _SHORTHANDS:
        return _SHORTHANDS[written.lower()]
    every = _EVERY.fullmatch(written)
    if every is None:
        return written
    count, unit = int(every[1]), every[2].lower()
    if unit == "m" and 0 < count < 60 and 60 % count == 0:
        return f"*/{count} * * * *"
    if unit == "m" and count == 60 or unit == "h" and count == 1:
        return "0 * * * *"
    if unit == "h" and 0 < count < 24 and 24 % count == 0:
        return f"0 */{count} * * *"
    if unit == "h" and count == 24 or unit == "d" and count == 1:
        return "0 0 * * *"
    raise ValueError(
        f"{schedule!r} can't be kept as a schedule: use minutes that divide an hour, hours that "
        "divide a day, or a five-field cron."
    )


def starts_at(routine: Routine) -> float | None:
    """When the run due at the routine's next time (`next_at`) starts: at that time for an exact
    routine, else at a moment from `early_minutes` before to `late_minutes` after it, picked from
    the routine and that time, so it is the same at every tick. A schedule's window as a whole is
    never more than half the time to its runs either side, so two runs start at least half that
    apart. A next time that isn't one of the schedule's (a run's `next_run` retry) never starts
    early, so the retry waits for its time. None while no run is due."""
    slot = routine.next_at
    if slot is None:
        return None
    timing = routine.saved_timing
    if timing.kind == "exact":
        return slot
    early, late = timing.early_minutes * 60, timing.late_minutes * 60
    if routine.schedule:
        gap = min(
            next_run(routine.schedule, routine.timezone, slot) - slot,
            slot - _previous_run(routine.schedule, routine.timezone, slot),
        )
        early, late = min(early, gap / 4), min(late, gap / 4)
        if next_run(routine.schedule, routine.timezone, slot - 1) != slot:
            early = 0
    span = int(early + late)
    seed = int(hashlib.sha256(f"{routine.id}:{slot}".encode()).hexdigest()[:12], 16)
    return slot - early + (seed % (span + 1) if span else 0)


def _previous_run(schedule: str, timezone: str, before: float) -> float:
    """The schedule's latest local occurrence strictly before the instant; a DST change may make
    it an hour out, which only narrows a flexible window."""
    zone = ZoneInfo(timezone)
    local = datetime.fromtimestamp(before, zone).replace(tzinfo=None)
    wall = croniter(schedule, local, max_years_between_matches=5).get_prev(datetime)
    return wall.replace(tzinfo=zone, fold=0).timestamp()


def one_off_at(local: str, timezone: str) -> float:
    """A one-off's moment from its local date and time, "2026-10-13T09:00", in `timezone`; a time
    the clocks skip that day is read as the hour before the change. ValueError if unreadable."""
    try:
        wall = datetime.fromisoformat(local)
    except ValueError as error:
        raise ValueError("Give the one-off's local date and time as YYYY-MM-DDTHH:MM.") from error
    if wall.tzinfo is not None:
        return wall.timestamp()
    return wall.replace(tzinfo=ZoneInfo(timezone), fold=0).timestamp()


def next_run(schedule: str, timezone: str, after: float) -> float:
    """Next local occurrence strictly after the instant, choosing the first DST fold only."""
    if len(schedule.split()) != 5 or not croniter.is_valid(schedule):
        raise ValueError("Use a five-field cron schedule or a one-off time.")
    zone = ZoneInfo(timezone)
    local = datetime.fromtimestamp(after, zone).replace(tzinfo=None)
    candidates = croniter(schedule, local, max_years_between_matches=5)
    for _ in range(100):
        wall = candidates.get_next(datetime)
        candidate = wall.replace(tzinfo=zone, fold=0)
        instant = candidate.timestamp()
        if (
            instant > after
            and datetime.fromtimestamp(instant, UTC).astimezone(zone).replace(tzinfo=None) == wall
        ):
            return instant
    raise ValueError("No valid local occurrence was found within the schedule horizon.")
