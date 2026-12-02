"""The campaigns Atlas made in the rep's Instantly workspaces, by connection: Atlas changes only
these, never a campaign it didn't make."""

import sqlite3

from atlas.store.db import transaction


def remember_made_campaign(
    database: sqlite3.Connection,
    connection_id: str,
    campaign_id: str,
    *,
    name: str,
    list_id: str | None,
    now: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO made_campaigns (connection_id, campaign_id, name, list_id,"
            " made_at) VALUES (?, ?, ?, ?, ?)",
            (connection_id, campaign_id.lower(), name, list_id, now),
        )


def made_campaign(database: sqlite3.Connection, connection_id: str, campaign_id: str) -> bool:
    """Whether Atlas made the campaign through this connection."""
    found = database.execute(
        "SELECT 1 FROM made_campaigns WHERE connection_id = ? AND campaign_id = ?",
        (connection_id, campaign_id.lower()),
    ).fetchone()
    return found is not None
