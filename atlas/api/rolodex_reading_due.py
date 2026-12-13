"""When each of the Rolodex's readings is due (`api.rolodex_reading` starts them): the hour's and
the day's, the first fill's next, and a reading of Glances; and when the last day's reading
began, which the day's reads Slack from."""

import sqlite3
from datetime import date, datetime, time, timedelta

from atlas.api import rolodex_batches as batches
from atlas.rolodex_sources import from_envelopes
from atlas.store import glances, rolodex_notes, rolodex_readings
from atlas.store import rolodex_to_read as to_read
from atlas.store.connections import Connection
from atlas.store.rolodex_readings import ReadingKind

# A first-fill reading that failed waits this long before the next starts, so a reading that
# can't run (the model unreachable) doesn't start again on every pass.
AFTER_A_FAILURE = timedelta(hours=1)
_BETWEEN_FILLS = timedelta(minutes=1)
_AFTER_NO_PROGRESS = timedelta(days=1)
_GIVEN_NOTES: tuple[ReadingKind, ...] = ("first_fill", "nightly", "documents", "upload")
_GLANCE_CHARS = 60_000


def hour_due(
    database: sqlite3.Connection,
    local: datetime,
    reading_time: str,
    read: list[Connection],
    *,
    fill_next: bool,
    carries_fill: bool = False,
) -> bool | None:
    """Whether this hour's reading is due, and if so whether it is the day's; None when it isn't
    due. It is the day's from the reading time, as an instant (the clocks may skip it), until an
    hourly reading that began since completed."""
    hour = local.replace(minute=0, second=0, microsecond=0).timestamp()
    since = rolodex_readings.last_began(database, "nightly")
    if since is not None and since >= hour:
        return None
    if not batches.looked_at_since(database, hour):
        return None
    # Compared as instants: a reading time the clocks skip (02:30 when they go forward at 02:00)
    # comes an hour later, 03:30, as RFC 5545 reads a time in the gap, and one they repeat is its
    # first time.
    starts = time.fromisoformat(reading_time)
    at = datetime.combine(local.date(), starts, local.tzinfo).timestamp()
    done = next(iter(rolodex_readings.recent_completed(database, "nightly", 1)), None)
    days = local.timestamp() >= at and (done is None or done < at)
    day_start = datetime.combine(local.date(), time.min, local.tzinfo).timestamp()
    ran_today_before_lint = done is not None and day_start <= done < at
    if days and (any(not from_envelopes(each.provider) for each in read) or ran_today_before_lint):
        return True
    if fill_next:
        return None
    handed = rolodex_readings.last_began(database, *_GIVEN_NOTES)
    notes_due = (handed is None or handed < hour) and any(
        note.left_at <= hour for note in rolodex_notes.pending(database)
    )
    new = (
        to_read.new_between(database, since or 0.0, hour)
        or to_read.left_waiting(database, hour)
        or notes_due
        or (carries_fill and to_read.waiting(database) > 0)
    )
    return days if new else None


def glances_due(database: sqlite3.Connection, local: datetime) -> glances.NewSince | None:
    """The Glances a reading of them is handed now, if one is due: a Glance was kept after
    the readings' mark and before the hour began, and no reading of Glances began this hour,
    or the last completed (its batch left some for the next). None when it isn't due."""
    hour = local.replace(minute=0, second=0, microsecond=0).timestamp()
    read_to = rolodex_readings.settle_glances_read_to(database)
    if not glances.kept_after(database, read_to, by=hour):
        return None
    last = rolodex_readings.last_ended(database, "glances")
    if last is not None and last[0] >= hour and last[1] != "completed":
        return None
    return glances.since(database, read_to, chars=_GLANCE_CHARS)


def fill_may_start(
    database: sqlite3.Connection, now: float, owed_now: str, *, mac_on_line: bool
) -> bool:
    """Whether the first fill's next reading may start now, given what it would begin owed
    (`rolodex_reading._owed_as_begun`) and whether the Mac is on the line."""
    last = database.execute(
        "SELECT r.started_at, t.status, r.owed, r.mac_on_line FROM rolodex_readings r"
        " LEFT JOIN tasks t ON t.id = r.task_id WHERE r.kind = 'first_fill'"
        " ORDER BY r.started_at DESC LIMIT 1"
    ).fetchone()
    if last is None:
        return True
    started, status, owed_then, mac_then = last
    if status == "failed":
        wait = AFTER_A_FAILURE
    elif owed_then == owed_now and bool(mac_then) == mac_on_line:
        wait = _AFTER_NO_PROGRESS
    else:
        wait = _BETWEEN_FILLS
    return now >= started + wait.total_seconds()


def days_reading_began(
    database: sqlite3.Connection, local: datetime, reading_time: str
) -> float | None:
    """When the last day's reading began: the first hourly one that completed, of those that
    began at or after the reading time on their own day (a later one that day was an hour's), in
    the last two days' readings; a failed one never swallows the day."""
    start = time.fromisoformat(reading_time)
    first_on: dict[date, float] = {}
    for began in sorted(rolodex_readings.recent_completed(database, "nightly", 48)):
        when = datetime.fromtimestamp(began, local.tzinfo)
        if when.time() >= start:
            first_on.setdefault(when.date(), began)
    return max(first_on.values(), default=None)
