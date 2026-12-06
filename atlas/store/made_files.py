"""The files Atlas made in the user's accounts, so that editing one it made, while only the user
can see it, needs no approval card."""

import sqlite3

from atlas.store.db import transaction


def remember_made(
    database: sqlite3.Connection, connection_id: str, file_id: str, *, now: float
) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO made_files (connection_id, file_id, made_at) VALUES (?, ?, ?)",
            (connection_id, file_id, now),
        )


def was_made(database: sqlite3.Connection, connection_id: str, file_id: str) -> bool:
    found = database.execute(
        "SELECT 1 FROM made_files WHERE connection_id = ? AND file_id = ?",
        (connection_id, file_id),
    ).fetchone()
    return found is not None
