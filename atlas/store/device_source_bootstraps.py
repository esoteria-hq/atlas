"""Device assessment scope identity survives reconnect while connector changes invalidate it."""

import hashlib
import json
import sqlite3
from collections.abc import Collection

from atlas.store.db import transaction


def observe(
    database: sqlite3.Connection, device_id: str, connectors: Collection[str], *, changed: bool
) -> str | None:
    encoded = json.dumps(sorted(connectors))
    row = database.execute(
        "SELECT connectors_json,revision FROM device_source_bootstraps WHERE device_id=?",
        (device_id,),
    ).fetchone()
    if row and row[0] == encoded and not changed:
        return None
    revision = row[1] + 1 if row else 1
    key = str(revision) + ":" + hashlib.sha256(encoded.encode()).hexdigest()
    with transaction(database):
        database.execute(
            "INSERT INTO device_source_bootstraps VALUES(?,?,?,?) ON CONFLICT(device_id) "
            "DO UPDATE SET connectors_json=excluded.connectors_json,revision=excluded.revision,"
            "scope_key=excluded.scope_key",
            (device_id, encoded, revision, key),
        )
    return key


def current(database: sqlite3.Connection, device_id: str, key: str) -> bool:
    row = database.execute(
        "SELECT 1 FROM device_source_bootstraps s JOIN devices d ON d.id=s.device_id "
        "WHERE s.device_id=? AND s.scope_key=? AND s.connectors_json=d.connectors",
        (device_id, key),
    ).fetchone()
    return row is not None
