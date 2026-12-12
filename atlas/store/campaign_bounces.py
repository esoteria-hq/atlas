"""Actual bounce observations invalidate an address without labeling a person as opting out."""

import sqlite3
from collections.abc import Sequence

from atlas.store.card_recipients import addresses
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


def bounced_among(database: sqlite3.Connection, handles: Sequence[str]) -> list[str]:
    """Each unique address in `handles` (lowercased, in input order) recorded as permanently
    bounced in `campaign_bounced_addresses`."""
    unique = list(
        dict.fromkeys(address.casefold() for address in addresses(list(handles)) if "@" in address)
    )
    if not unique:
        return []
    placeholders = ",".join("?" for _ in unique)
    rows = database.execute(
        f"SELECT email FROM campaign_bounced_addresses WHERE email IN ({placeholders})",
        tuple(unique),
    ).fetchall()
    hit = {str(row[0]).casefold() for row in rows}
    return [address for address in unique if address in hit]


def refusal(bounced_addresses: Sequence[str]) -> str:
    """Clear refusal naming the address(es) that permanently bounced."""
    joined = ", ".join(bounced_addresses)
    pronoun = "this address" if len(bounced_addresses) == 1 else "these addresses"
    return f"Not sent to {joined} (bounced permanently); tell the user. Do not try {pronoun} again."
