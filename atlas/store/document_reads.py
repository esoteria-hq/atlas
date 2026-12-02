"""When the rep first opened a file document that starts unread (a routine's report): the first
stamp is kept."""

import sqlite3

from atlas.store.db import transaction


def read_at(database: sqlite3.Connection, file_id: str) -> float | None:
    row = database.execute("SELECT read_at FROM document_reads WHERE file_id=?", (file_id,))
    found = row.fetchone()
    return float(found[0]) if found else None


def read(database: sqlite3.Connection, file_id: str, now: float) -> float:
    """Stamp `file_id` read at `now` unless it was already; the stamp it keeps."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO document_reads(file_id,read_at) VALUES(?,?)", (file_id, now)
        )
    stamp = read_at(database, file_id)
    assert stamp is not None
    return stamp
