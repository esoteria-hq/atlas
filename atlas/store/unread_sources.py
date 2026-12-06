"""The readers Atlas hasn't read successfully for an hour, one row each in `source_positions`
under `unread:<reader key>`."""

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
    return [
        str(row[0]).removeprefix(_PREFIX)
        for row in database.execute(
            "SELECT product FROM source_positions WHERE connection_id=? "
            "AND substr(product,1,length(?))=?",
            (connection_id, _PREFIX, _PREFIX),
        )
    ]


def forget(database: sqlite3.Connection, connection_id: str | None = None) -> None:
    """No reader of the connection, or of any connection, is unread."""
    with transaction(database):
        database.execute(
            "DELETE FROM source_positions WHERE substr(product,1,length(?))=? "
            "AND (? IS NULL OR connection_id=?)",
            (_PREFIX, _PREFIX, connection_id, connection_id),
        )


def products(database: sqlite3.Connection, connection_id: str) -> set[str]:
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
