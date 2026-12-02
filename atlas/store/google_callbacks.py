"""Google delivery acknowledgement is durable and independent of resource reading."""

import sqlite3

from atlas.store import source_wakes
from atlas.store.db import transaction


def receive(
    database: sqlite3.Connection,
    route: str,
    delivery: str,
    product: str,
    connection_id: str,
    now: float,
) -> bool:
    """Return duplicate; a new verified notice wakes only its independently retained reader."""
    with transaction(database):
        inserted = database.execute(
            "INSERT OR IGNORE INTO google_callback_receipts VALUES(?,?,?)", (route, delivery, now)
        ).rowcount
        if inserted:
            source_wakes.wake(database, connection_id, product, now)
        database.execute(
            "DELETE FROM google_callback_receipts WHERE received_at<?", (now - 7 * 86400,)
        )
    return not bool(inserted)
