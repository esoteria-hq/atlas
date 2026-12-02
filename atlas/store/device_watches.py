"""Selected Device watch identities and bounded cursors persist independently of Wiki reads."""

import json
import sqlite3
import uuid
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class Watch:
    id: str
    device_id: str
    connector: str
    resource: str
    enabled: bool
    revision: int
    scope_key: str
    version: str | None
    native_fingerprint: str | None
    vault_id: str | None
    next_at: float
    last_observed_at: float | None
    problem: str | None
    cursor: str | None
    window_json: str | None
    covered_until: float | None = None


def listed(database: sqlite3.Connection) -> list[Watch]:
    return [
        Watch(*row) for row in database.execute("SELECT * FROM device_source_watches ORDER BY id")
    ]


def find(database: sqlite3.Connection, watch_id: str) -> Watch | None:
    row = database.execute("SELECT * FROM device_source_watches WHERE id=?", (watch_id,)).fetchone()
    return Watch(*row) if row else None


def scope(database: sqlite3.Connection, device_id: str) -> str | None:
    row = database.execute(
        "SELECT scope_key FROM device_source_bootstraps WHERE device_id=?", (device_id,)
    ).fetchone()
    return row[0] if row else None


def save(
    database: sqlite3.Connection,
    device_id: str,
    connector: str,
    resource: str,
    scope_key: str,
    enabled: bool,
    version: str | None,
    native_fingerprint: str | None,
    vault_id: str | None,
    now: float,
) -> Watch:
    with transaction(database):
        database.execute(
            "INSERT INTO device_source_watches VALUES(?,?,?,?,?,1,?,?,?,?,?,?,NULL,NULL,NULL,NULL) "
            "ON CONFLICT(device_id,connector,resource) DO UPDATE SET enabled=excluded.enabled,"
            "revision=revision+1,scope_key=excluded.scope_key,version=excluded.version,"
            "native_fingerprint=excluded.native_fingerprint,vault_id=excluded.vault_id,"
            "next_at=excluded.next_at,last_observed_at=excluded.last_observed_at,"
            "problem=NULL,cursor=NULL,window_json=NULL,covered_until=NULL",
            (
                uuid.uuid4().hex,
                device_id,
                connector,
                resource,
                enabled,
                scope_key,
                version,
                native_fingerprint,
                vault_id,
                now,
                now,
            ),
        )
    return next(
        w
        for w in listed(database)
        if w.device_id == device_id and w.connector == connector and w.resource == resource
    )


def observed(
    database: sqlite3.Connection,
    watch: Watch,
    version: str | None,
    native: str | None,
    now: float,
    *,
    again_at: float,
    cursor: str | None = None,
    window: str | None = None,
    covered: float | None = None,
) -> None:
    """`covered`: the end of a file-change window read to its last page; kept when None."""
    database.execute(
        "UPDATE device_source_watches SET version=?,native_fingerprint=?,last_observed_at=?,"
        "next_at=?,problem=NULL,cursor=?,window_json=?,covered_until=COALESCE(?,covered_until) "
        "WHERE id=? AND revision=?",
        (version, native, now, again_at, cursor, window, covered, watch.id, watch.revision),
    )


def window(watch: Watch, now: float, catchup_days: int) -> list[float]:
    """The file-change window to read: the one being paged, else from the last completed
    window's end (or the last check) with a minute's overlap, never before the catch-up horizon."""
    if watch.window_json:
        return json.loads(watch.window_json)
    covered = watch.covered_until or watch.last_observed_at or now
    return [max(now - catchup_days * 86400, covered - 60), now + 1]


def problem(database: sqlite3.Connection, watch: Watch, words: str, now: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE device_source_watches SET problem=?,next_at=? WHERE id=? AND revision=?",
            (words[:1000], now + 60, watch.id, watch.revision),
        )
