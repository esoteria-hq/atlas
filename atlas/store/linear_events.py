"""Verified event receipts persist before acknowledgement and survive executor restarts."""

import sqlite3
from uuid import uuid4

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

OCCURRENCE = "linear:"


def receive(
    database: sqlite3.Connection,
    route: str,
    connection: str,
    routine: str,
    revision: int,
    delivery: str,
    digest: str,
    payload: str,
    now: float,
) -> bool:
    with transaction(database):
        cursor = database.execute(
            "INSERT OR IGNORE INTO linear_event_receipts(id,route,connection_id,routine_id,"
            "revision,delivery_id,payload_hash,payload,received_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (uuid4().hex, route, connection, routine, revision, delivery, digest, payload, now),
        )
    return cursor.rowcount == 1


def pending(database: sqlite3.Connection, now: float, *, ambient: bool = True):
    """The oldest due receipts; ambient ones (no routine) wait out paused proactivity unread."""
    return database.execute(
        "SELECT id,route,connection_id,routine_id,revision,payload FROM linear_event_receipts "
        "WHERE handled=0 AND retry_at<=? AND (? OR routine_id<>'') ORDER BY received_at LIMIT 20",
        (now, ambient),
    ).fetchall()


def handled(database: sqlite3.Connection, receipt: str, *, why: str | None = None) -> None:
    """`why` is None when the delivery became work, else why it didn't, in an Admin's words."""
    with transaction(database):
        database.execute(
            "UPDATE linear_event_receipts SET handled=1,problem=NULL,handled_reason=? WHERE id=?",
            (why, receipt),
        )


def problem(database: sqlite3.Connection, receipt: str, words: str, now: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE linear_event_receipts SET problem=?,retry_at=? WHERE id=?",
            (words, now + 60, receipt),
        )


def defer(database: sqlite3.Connection, receipt: str, now: float) -> None:
    """A receipt whose work found no room waits as long again as it has, up to two minutes."""
    with transaction(database):
        database.execute(
            "UPDATE linear_event_receipts SET retry_at=?+min(120,max(1,?-received_at)) WHERE id=?",
            (now, now, receipt),
        )


def due_on_start(database: sqlite3.Connection, now: float) -> None:
    """Every receipt left waiting is due once the engine starts: it waited for the provider or
    for room as they were before the restart, not as they are now."""
    with transaction(database):
        database.execute(
            "UPDATE linear_event_receipts SET retry_at=? WHERE handled=0 AND retry_at>?",
            (now, now),
        )


def health(
    database: sqlite3.Connection, connection_id: str
) -> tuple[float | None, int, str | None]:
    last = database.execute(
        "SELECT max(received_at) FROM linear_event_receipts WHERE connection_id=?", (connection_id,)
    ).fetchone()[0]
    pending = database.execute(
        "SELECT count(*) FROM linear_event_receipts WHERE connection_id=? AND handled=0",
        (connection_id,),
    ).fetchone()[0]
    row = database.execute(
        "SELECT problem FROM linear_event_receipts WHERE connection_id=? AND handled=0 "
        "AND problem IS NOT NULL ORDER BY received_at DESC LIMIT 1",
        (connection_id,),
    ).fetchone()
    return last, pending, row[0] if row else None


def forget_handled(database: sqlite3.Connection) -> None:
    with transaction(database):
        database.execute("UPDATE linear_event_receipts SET payload='' WHERE handled=1")


FORGETTING = (
    Step(
        "handled Linear deliveries",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_handled(forgetting.database),
    ),
)
