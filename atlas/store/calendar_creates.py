"""An invite's stable submission identity survives a dropped response or server restart."""

import sqlite3

from atlas.store.db import transaction


def begin(
    database: sqlite3.Connection, request_id: str, connection_id: str, params: str
) -> str | None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO calendar_creates(request_id, connection_id, params)"
            " VALUES(?,?,?)",
            (request_id, connection_id, params),
        )
        row = database.execute(
            "SELECT connection_id, params, event_id FROM calendar_creates WHERE request_id=?",
            (request_id,),
        ).fetchone()
    if row[0] != connection_id or row[1] != params:
        raise ValueError("That submission already belongs to a different invitation.")
    return row[2]


def created(database: sqlite3.Connection, request_id: str, event_id: str, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE calendar_creates SET event_id=?, created_at=? WHERE request_id=?",
            (event_id, now, request_id),
        )


def sent(database: sqlite3.Connection) -> list[tuple[str, str | None, str, float]]:
    """Each invite that went, with when: its request id, the meeting it made as Atlas keeps it
    (None until Atlas has read it), the params it was asked with (JSON) and its time. Invites from
    before their time was kept aren't listed."""
    return [
        (str(r[0]), None if r[1] is None else str(r[1]), str(r[2]), float(r[3]))
        for r in database.execute(
            "SELECT c.request_id, (SELECT m.id FROM meetings m WHERE m.connection_id ="
            " c.connection_id AND m.event_id = c.event_id LIMIT 1), c.params, c.created_at"
            " FROM calendar_creates c WHERE c.event_id IS NOT NULL AND c.created_at IS NOT NULL"
        )
    ]
