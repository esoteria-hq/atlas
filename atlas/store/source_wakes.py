"""Source notice generations prevent callbacks arriving during reads from losing their wake."""

import sqlite3

from atlas.store.db import transaction


def read(database: sqlite3.Connection, connection_id: str, product: str) -> int:
    row = database.execute(
        "SELECT generation FROM source_wakes WHERE connection_id=? AND product=?",
        (connection_id, product),
    ).fetchone()
    return row[0] if row else 0


def due(database: sqlite3.Connection, connection_id: str, product: str) -> bool:
    row = database.execute(
        "SELECT generation>acknowledged FROM source_wakes WHERE connection_id=? AND product=?",
        (connection_id, product),
    ).fetchone()
    return bool(row and row[0])


def finish(
    database: sqlite3.Connection, connection_id: str, product: str, generation: int, now: float
) -> None:
    """A notice arriving during the read leaves the current cursor due for another read."""
    with transaction(database):
        database.execute(
            "UPDATE source_wakes SET acknowledged=MAX(acknowledged,?) "
            "WHERE connection_id=? AND product=?",
            (generation, connection_id, product),
        )
        if due(database, connection_id, product):
            database.execute(
                "UPDATE source_positions SET next_at=MIN(next_at,?) "
                "WHERE connection_id=? AND product=?",
                (now, connection_id, product),
            )


def wake(database: sqlite3.Connection, connection_id: str, product: str, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO source_wakes(connection_id,product,generation) VALUES(?,?,1) "
            "ON CONFLICT(connection_id,product) DO UPDATE SET generation=generation+1",
            (connection_id, product),
        )
        database.execute(
            "UPDATE source_positions SET next_at=MIN(next_at,?) "
            "WHERE connection_id=? AND product=?",
            (now, connection_id, product),
        )
