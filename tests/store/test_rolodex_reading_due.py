"""The day's reading is due once a day, also on the day the clocks skip the reading time."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas import config
from atlas.api.rolodex_reading_due import hour_due
from atlas.store import rolodex_readings, tasks
from atlas.store.connections import list_connections, save_connection
from atlas.store.sessions import Message, add_message, create_session

NEW_YORK = ZoneInfo("America/New_York")


def _began(database: sqlite3.Connection, at: datetime) -> None:
    """An hourly reading that began `at` and completed."""
    now = at.timestamp()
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
    database.execute("UPDATE tasks SET status='completed' WHERE id=?", (task.id,))
    day = at.date().isoformat()
    rolodex_readings.record(database, "nightly", task.id, day=day, now=now, mac_on_line=False)


def test_one_days_reading_when_the_clocks_skip_the_reading_time(
    database: sqlite3.Connection,
) -> None:
    """02:30 doesn't happen in New York on 2026-03-08: it comes as 03:30, as RFC 5545 reads a time
    the clocks skip, so the day's reading is the 04:00 one, and no other."""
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
