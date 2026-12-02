"""Which Trail rows the rep has seen on What Atlas did: a row is raised until read, and anything
older than a week counts as seen, so a new Atlas never raises its whole past."""

import sqlite3
from collections.abc import Iterable

from atlas.store.db import transaction

# Older than this, a row counts as seen whether or not the rep read it.
SEEN_AFTER = 7 * 24 * 60 * 60.0
# A seen mark outlives the week by a day, then goes: its row counts as seen by age by then.
_KEEP = SEEN_AFTER + 24 * 60 * 60.0


def seen_ids(database: sqlite3.Connection) -> set[str]:
    return {str(row[0]) for row in database.execute("SELECT id FROM trail_seen")}


def mark_seen(database: sqlite3.Connection, ids: Iterable[str], *, now: float) -> None:
    """Mark `ids` seen now, and drop marks old enough that their rows count as seen by age."""
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO trail_seen (id, seen_at) VALUES (?, ?)",
            [(each, now) for each in set(ids)],
        )
        database.execute("DELETE FROM trail_seen WHERE seen_at < ?", (now - _KEEP,))
