"""The readers Atlas hasn't read successfully for an hour (`api.quiet_sources`), one row each in
`source_positions` under `unread:<reader key>`, kept from the moment the episode began until a
read succeeds: its marker is the product's name as `source.list` shows it, and its
`last_observed_at` when the episode began. A product of an account is unread while any of its
readers is (an account may have many calendars): its ERROR is logged once as that begins, the
server's alarm counts each account's unread products (`proactive.run_metrics`), and the product's
health reads Interrupted, which makes its connection's Stuck card (`api.stuck_connections`). A
reader Atlas isn't meant to read any more has no row (`api.quiet_sources`)."""

import sqlite3

from atlas.store import source_positions
from atlas.store.db import transaction

_PREFIX = "unread:"


def began(
    database: sqlite3.Connection, connection_id: str, key: str, product: str, *, now: float
) -> bool:
    """The reader at `key` is unread from `now`; True when this makes `product` unread, no other
    reader of it being unread already."""
    if source_positions.find(database, connection_id, _PREFIX + key) is not None:
        return False
    first = product not in products(database, connection_id)
    source_positions.save(
        database,
        connection_id,
        _PREFIX + key,
        product,
        None,
        now,
        again_at=source_positions.UNTIL_WOKEN,
    )
    return first


def ended(database: sqlite3.Connection, connection_id: str, key: str) -> None:
    """The reader at `key` read successfully again; a reader that wasn't unread writes nothing."""
    if source_positions.find(database, connection_id, _PREFIX + key) is not None:
        source_positions.forget(database, connection_id, _PREFIX + key)


def keys(database: sqlite3.Connection, connection_id: str) -> list[str]:
    """The keys of the connection's readers that are unread."""
    return [
        str(row[0]).removeprefix(_PREFIX)
        for row in database.execute(
            "SELECT product FROM source_positions WHERE connection_id=? "
            "AND substr(product,1,length(?))=?",
            (connection_id, _PREFIX, _PREFIX),
        )
    ]


def forget(database: sqlite3.Connection, connection_id: str | None = None) -> None:
    """No reader of the connection, or of any connection, is unread: Atlas isn't meant to read
    them now (`api.quiet_sources.not_reading`)."""
    with transaction(database):
        database.execute(
            "DELETE FROM source_positions WHERE substr(product,1,length(?))=? "
            "AND (? IS NULL OR connection_id=?)",
            (_PREFIX, _PREFIX, connection_id, connection_id),
        )


def products(database: sqlite3.Connection, connection_id: str) -> set[str]:
    """The products of the connection with a reader unread."""
    return {
        row[0]
        for row in database.execute(
            "SELECT marker FROM source_positions WHERE connection_id=? "
            "AND substr(product,1,length(?))=?",
            (connection_id, _PREFIX, _PREFIX),
        )
    }


def count(database: sqlite3.Connection) -> int:
    """How many products of every connection are unread, each account's counted once."""
    return int(
        database.execute(
            "SELECT count(DISTINCT connection_id || ' ' || marker) FROM source_positions "
            "WHERE substr(product,1,length(?))=?",
            (_PREFIX, _PREFIX),
        ).fetchone()[0]
    )
