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


def test_mail_only_user_still_gets_daily_lint_after_earlier_hourly_reading(
    database: sqlite3.Connection,
) -> None:
    from atlas.store import rolodex_envelopes

    config.save_rep_timezone("America/New_York")
    conn = save_connection(
        database, provider="google", address="maya@northwind.io", name="", scopes=(), now=1
    )
    read = list_connections(database)
    afternoon = datetime(2026, 3, 10, 14, 0, tzinfo=NEW_YORK)
    evening = datetime(2026, 3, 10, 21, 0, tzinfo=NEW_YORK)
    _began(database, afternoon)
    for part in ("mail", "calendar"):
        rolodex_envelopes.read_of(
            database,
            conn.id,
            part,
            connected_at=1.0,
            reads_back_to=afternoon.timestamp(),
        )
        rolodex_envelopes.read_back(
            database,
            conn.id,
            part,
            (),
            cursor=None,
            reached=evening.timestamp(),
            done=True,
            now=evening.timestamp(),
        )
    assert hour_due(database, evening, "21:00", read, fill_next=False) is True
