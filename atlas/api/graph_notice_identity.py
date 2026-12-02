"""Real Graph source versions deduplicate receipts; identity-only notices retain durable wakes."""

import hashlib
import json
import sqlite3

from atlas.api.contracts.graph_events import GraphNotification
from atlas.store import source_wakes


def version(
    database: sqlite3.Connection,
    connection_id: str,
    product: str,
    resource: str,
    notification: GraphNotification,
    now: float,
) -> str:
    """Identity-only bodies recur for later edits; fresh current reads deduplicate their state."""
    data = notification.resourceData or {}
    etag = data.get("@odata.etag") or data.get("etag")
    if etag:
        return hashlib.sha256(
            json.dumps([resource, etag, notification.changeType]).encode()
        ).hexdigest()
    key = product + ":notice:" + resource
    source_wakes.wake(database, connection_id, key, now)
    return "notice:" + str(source_wakes.read(database, connection_id, key))
