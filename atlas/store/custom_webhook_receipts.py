"""Signed custom webhook receipts deduplicate replays within a generation and prove its tests."""

import sqlite3

from atlas.store.db import transaction

# A signature is fresh for 300 s either side of its stamp, so a replay is refused after 600 s.
REPLAY_SECONDS = 600
# webhook.history shows a route's latest twenty deliveries.
HISTORY = 20


def record(
    database: sqlite3.Connection, route: str, generation: int, delivery_id: str, now: float
) -> bool:
    """False for a replay of this generation's delivery. Prunes what no replay can reach, keeping
    the route's history and each generation's newest receipt, its proof of a signed test."""
    with transaction(database):
        inserted = database.execute(
            "INSERT OR IGNORE INTO custom_webhook_receipts VALUES(?,?,?,?)",
            (route, delivery_id, generation, now),
        ).rowcount
        database.execute(
            "DELETE FROM custom_webhook_receipts WHERE route=? AND received_at<? "
            "AND rowid NOT IN (SELECT rowid FROM custom_webhook_receipts WHERE route=? "
            "ORDER BY received_at DESC,delivery_id LIMIT ?) "
            "AND rowid NOT IN (SELECT max(rowid) FROM custom_webhook_receipts WHERE route=? "
            "GROUP BY generation)",
            (route, now - REPLAY_SECONDS, route, HISTORY, route),
        )
    return bool(inserted)
