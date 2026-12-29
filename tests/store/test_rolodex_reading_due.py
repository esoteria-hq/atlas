"""The day's reading is due once a day, also on the day the clocks skip the reading time, and the
first fill's next waits by how its last ended."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from atlas import config
from atlas.api.rolodex_reading_due import fill_may_start, hour_due
from atlas.store import rolodex_readings, tasks
from atlas.store.connections import list_connections, save_connection
from atlas.store.sessions import Message, add_message, create_session

NEW_YORK = ZoneInfo("America/New_York")


def _began(database: sqlite3.Connection, at: datetime) -> None:
    now = at.timestamp()
    task_id = _ended(database, now, "completed")
    day = at.date().isoformat()
    rolodex_readings.record(database, "nightly", task_id, day=day, now=now, mac_on_line=False)


def _ended(database: sqlite3.Connection, now: float, status: str) -> str:
    create_session(database, f"s-{now}", source="job", model="m", now=now)
    message_id = add_message(database, f"s-{now}", Message("user", "read"), now=now)
    task = tasks.begin(
        database,
        session_id=f"s-{now}",
        message_id=message_id,
        instruction="read",
        trigger="job",
        toolset="rolodex_reading",
        owner="test",
        now=now,
    )
    database.execute("UPDATE tasks SET status=? WHERE id=?", (status, task.id))
    return task.id


def test_one_days_reading_when_the_clocks_skip_the_reading_time(
    database: sqlite3.Connection,
) -> None:
    """02:30 doesn't happen in New York on 2026-03-08: RFC 5545 reads it as 03:30."""
    config.save_rep_timezone("America/New_York")
    save_connection(
        database, provider="attio", address="maya@northwind.io", name="", scopes=(), now=1
    )
    read = list_connections(database)
    three = datetime(2026, 3, 8, 3, 0, tzinfo=NEW_YORK)
    assert hour_due(database, three, "02:30", read, fill_next=False) is None

    four = datetime(2026, 3, 8, 4, 0, tzinfo=NEW_YORK)
    assert hour_due(database, four, "02:30", read, fill_next=False) is True
    _began(database, four)

    five = datetime(2026, 3, 8, 5, 0, tzinfo=NEW_YORK)
    assert hour_due(database, five, "02:30", read, fill_next=False) is None


@pytest.mark.parametrize(
    ("status", "owed_now", "mac_now", "waits"),
    [
        ("failed", "8 left", False, 3600),
        ("completed", "8 left", False, 24 * 3600),
        ("completed", "3 left", False, 60),
        ("completed", "8 left", True, 60),
    ],
)
def test_the_first_fills_next_reading_waits_by_how_the_last_ended(
    database: sqlite3.Connection, status: str, owed_now: str, mac_now: bool, waits: int
) -> None:
    task_id = _ended(database, 1_000.0, status)
    rolodex_readings.record(
        database,
        "first_fill",
        task_id,
        day="2026-03-08",
        now=1_000.0,
        mac_on_line=False,
        owed="8 left",
    )

    def may_start(at: float) -> bool:
        return fill_may_start(database, at, lambda: owed_now, mac_on_line=mac_now)

    assert not may_start(1_000.0 + waits - 1)
    assert may_start(1_000.0 + waits)


def test_an_hours_wait_after_a_failure_never_counts_who_is_left(
    database: sqlite3.Connection,
) -> None:
    rolodex_readings.record(
        database,
        "first_fill",
        _ended(database, 1_000.0, "failed"),
        day="2026-03-08",
        now=1_000.0,
        mac_on_line=False,
        owed="8 left",
    )

    def counts() -> str:
        raise AssertionError("everyone left to read was counted on a pass that only waits")

    assert not fill_may_start(database, 1_060.0, counts, mac_on_line=False)
