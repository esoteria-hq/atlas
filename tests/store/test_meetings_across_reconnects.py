"""A meeting saved again through a new connection of the same calendar account is the meeting
Atlas keeps (ESO-333), and its row stays as the release before wrote it."""

import sqlite3
from pathlib import Path

from atlas.store import meetings
from atlas.store.connections import find_connection, save_connection

MIGRATIONS = Path(meetings.__file__).parent / "migrations"
ACCOUNT = "google:user@example.com"


def _event(database: sqlite3.Connection, connection_id: str, account: str | None) -> str:
    snapshot: meetings.Json = {
        "title": "Acme call",
        "start": "2026-10-10T15:00:00+00:00",
        "end": "2026-10-10T16:00:00+00:00",
        "attendees": [],
    }
    saved = meetings.save_meeting(
        database,
        snapshot,
        connection_id=connection_id,
        calendar_id="primary",
        event_id="acme",
        account=account,
    )
    return str(saved["id"])


def test_the_same_account_reconnected_keeps_the_meeting_read_through_its_new_connection(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    first = _event(database, "first", ACCOUNT)
    assert _event(database, "second", ACCOUNT) == first
    assert meetings.calendar_reference(database, first) == ("second", "primary", "acme")
    assert meetings.of_event(database, "acme", ["second"]) == first
    assert meetings.account_of(database, first) == ACCOUNT


def test_another_account_has_a_meeting_of_its_own(database_in_memory: sqlite3.Connection) -> None:
    database = database_in_memory
    first = _event(database, "first", ACCOUNT)
    assert _event(database, "other", "google:other@example.com") != first


def test_the_release_before_still_saves_the_event_beside_a_reconnected_meeting(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    first = _event(database, "first", ACCOUNT)
    _event(database, "second", ACCOUNT)
    # The release before names no account and knows the meeting by its first connection: it
    # saves the event under the new connection's own id, and nothing it can't write is in the way.
    assert _event(database, "second", None) != first
    assert database.execute("SELECT count(*) FROM meetings").fetchone()[0] == 2


def test_the_migration_names_each_meeting_s_account_as_the_code_does(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    connection = save_connection(
        database, provider="google", address="User@example.com", name="", scopes=(), now=0.0
    )
    meeting = _event(database, connection.id, None)
    sql = (MIGRATIONS / "202611261200_meetings_know_their_account.sql").read_text()
    backfill = sql[sql.index("UPDATE meetings") : sql.index(";", sql.index("UPDATE meetings"))]
    database.execute(backfill)
    found = find_connection(database, connection.id)
    assert found is not None
    assert meetings.account_of(database, meeting) == meetings.calendar_account(found)
