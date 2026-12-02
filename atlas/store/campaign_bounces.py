"""Actual bounce observations invalidate an address without labeling a person as opting out."""

import sqlite3

from atlas.store.db import transaction


def record(database: sqlite3.Connection, campaign_id: str, email: str, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO campaign_bounced_addresses "
            "SELECT email,id,? FROM campaign_events WHERE campaign_id=? AND email=? "
            "AND kind='bounce' ORDER BY observed_at DESC LIMIT 1",
            (now, campaign_id, email.casefold()),
        )


def bounced(database: sqlite3.Connection, email: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM campaign_bounced_addresses WHERE email=?", (email.casefold(),)
        ).fetchone()
        is not None
    )


def any_bounced(database: sqlite3.Connection) -> bool:
    return (
        database.execute("SELECT 1 FROM campaign_bounced_addresses LIMIT 1").fetchone() is not None
    )
