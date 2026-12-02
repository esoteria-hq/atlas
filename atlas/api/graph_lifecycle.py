"""Graph subscription lifecycle demands wait apart from error text until maintenance succeeds."""

import sqlite3

from atlas.store import source_positions

_KEPT = ("subscriptionRemoved", "reauthorizationRequired")


def _key(position_key: str) -> str:
    return "graph-lifecycle:" + position_key.removeprefix("graph:")


def receive(
    database: sqlite3.Connection, connection_id: str, position_key: str, event: str, now: float
) -> None:
    """Keeps a removal or reauthorization demand; a removal is never replaced by a
    reauthorization, since recreating the subscription answers both."""
    if event not in _KEPT:
        return
    held = source_positions.find(database, connection_id, _key(position_key))
    if held and held.marker == "subscriptionRemoved":
        return
    source_positions.save(
        database, connection_id, _key(position_key), event, None, now, again_at=now
    )


def pending(
    database: sqlite3.Connection, connection_id: str, position_key: str
) -> source_positions.Position | None:
    return source_positions.find(database, connection_id, _key(position_key))


def handled(
    database: sqlite3.Connection,
    connection_id: str,
    position_key: str,
    held: source_positions.Position | None,
) -> None:
    """Clears the demand maintenance answered; one received meanwhile stays for the next pass."""
    if held:
        source_positions.forget(
            database, connection_id, _key(position_key), observed_at=held.last_observed_at
        )
