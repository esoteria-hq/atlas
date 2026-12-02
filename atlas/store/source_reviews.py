"""Connection reviews by provider account identity, which outlive the connection's own rows."""

import sqlite3

from atlas.store.connections import Connection


def covered_since(database: sqlite3.Connection, account: Connection, grants: str) -> float | None:
    """When the account's coverage under these grants last caught up; None when it never had a
    review with them."""
    row = database.execute(
        "SELECT covered_at FROM source_account_reviews WHERE provider=? AND account_key=? "
        "AND grants=?",
        (account.provider, account.account_key, grants),
    ).fetchone()
    return row[0] if row else None


def reviewed(database: sqlite3.Connection, account: Connection, grants: str, now: float) -> None:
    database.execute(
        "INSERT INTO source_account_reviews VALUES(?,?,?,?) "
        "ON CONFLICT(provider,account_key) DO UPDATE SET grants=excluded.grants,"
        "covered_at=excluded.covered_at",
        (account.provider, account.account_key, grants, now),
    )


def covered(database: sqlite3.Connection, account: Connection, now: float) -> None:
    database.execute(
        "UPDATE source_account_reviews SET covered_at=? WHERE provider=? AND account_key=?",
        (now, account.provider, account.account_key),
    )
