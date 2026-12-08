"""What Atlas read from one Google account, deleted when the user disconnects it and asks for
that: the changes it noticed there (with the app items and decisions made of them), first
discovery's threads and quotes, the passages it read to save knowledge, the marks of what it
looked at, and the account's meetings with their briefs, in one transaction with the connection's
own row, which takes the rest with it (its read positions, wakes, envelopes and their people: ON
DELETE CASCADE). From then on those tables refuse a row for the connection
(`forgotten_connections`), so a read still under way keeps nothing; and since the record and the
connection go together, an account connected again comes back under a new id.

It keeps what the user and Atlas made: chats, the Rolodex, memory, cards and What Atlas did, a
meeting Atlas recorded with its write-up, and the files Atlas put in the user's Drive. Forget
everything deletes those. Each step deletes what is there, so running it again ends the same."""

import sqlite3
from collections.abc import Iterable

from atlas.store.connections import Connection, delete_connection
from atlas.store.db import transaction
from atlas.store.meetings import calendar_account

# Each table holding what Atlas read from a connection, by its connection_id column; a table
# another one names comes after it (discovery_batches names proactive_observations).
_BY_CONNECTION = (
    "discovery_batches",
    "discovery_findings",
    "discovery_threads",
    "discovery_account_identities",
    "discovery_accounts",
    "proactive_observations",
    "knowledge_sources",
    "task_source_origins",
    "source_observation_watermarks",
    "review_source_guards",
    "open_item_coverage",
    "thread_touches",
    "rolodex_threads_read",
    "last_looked",
)


def forget_notices(database: sqlite3.Connection, routes: Iterable[str]) -> None:
    """Delete the notices Google sent on a connection's `routes`, while they are still known: the
    routes go before the connection does."""
    with transaction(database):
        database.executemany(
            "DELETE FROM google_callback_receipts WHERE route = ?", [(route,) for route in routes]
        )


def forget(database: sqlite3.Connection, connection: Connection) -> None:
    """Delete what Atlas read from `connection`'s account, and the connection, in one
    transaction."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO forgotten_connections(id) VALUES(?)", (connection.id,)
        )
        for table in _BY_CONNECTION:
            database.execute(f"DELETE FROM {table} WHERE connection_id = ?", (connection.id,))
        database.execute(
            "DELETE FROM meetings WHERE (connection_id = ? OR account = ?)"
            " AND id NOT IN (SELECT meeting_id FROM recordings)",
            (connection.id, calendar_account(connection)),
        )
        database.execute(
            "DELETE FROM source_account_reviews WHERE provider = ? AND account_key = ?",
            (connection.provider, connection.account_key),
        )
        delete_connection(database, connection.id)
