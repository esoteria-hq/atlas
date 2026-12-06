"""The rep's Devices as last seen on the device line: each one's name, platform, the apps switched
on there, when it was last seen, the zone its clock was last in, the gateway Device it last
signed in as, and whether the cloud computer's browsing goes through it (`mac_route`); and each
website Device's browser clock (`website_clocks`)."""

import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class StoredDevice:
    id: str
    name: str
    platform: str
    connectors: tuple[str, ...]
    last_seen: float
    signed_in_as: str | None = None


def seen(
    database: sqlite3.Connection,
    device_id: str,
    *,
    name: str,
    platform: str,
    connectors: Collection[str],
    now: float,
) -> None:
    """Record the Device as it says it is now."""
    with transaction(database):
        database.execute(
            "INSERT INTO devices (id, name, platform, connectors, last_seen) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name, platform = excluded.platform,"
            " connectors = excluded.connectors, last_seen = excluded.last_seen",
            (device_id, name, platform, json.dumps(sorted(connectors)), now),
        )


def signed_in(database: sqlite3.Connection, device_id: str, signed_in_as: str | None) -> None:
    """The gateway Device the computer's line came through now; None leaves the one it had."""
    if signed_in_as is None:
        return
    with transaction(database):
        database.execute(
            "UPDATE devices SET signed_in_as = ? WHERE id = ?", (signed_in_as, device_id)
        )


def mac_route_switched(database: sqlite3.Connection, device_id: str, on: bool) -> None:
    """The Device said the cloud computer's browsing goes through it, or no longer does."""
    with transaction(database):
        database.execute("UPDATE devices SET mac_route = ? WHERE id = ?", (int(on), device_id))


def mac_route_on(database: sqlite3.Connection) -> bool:
    """Whether any Device last said the cloud computer's browsing goes through it."""
    return database.execute("SELECT 1 FROM devices WHERE mac_route = 1").fetchone() is not None


def with_connector(database: sqlite3.Connection, reach: str) -> list[StoredDevice]:
    """The Devices that last said `reach` is switched on there, the one seen last first."""
    rows = database.execute(
        "SELECT id, name, platform, connectors, last_seen, signed_in_as FROM devices"
        " ORDER BY last_seen DESC"
    ).fetchall()
    devices = [
        StoredDevice(row[0], row[1], row[2], tuple(json.loads(row[3])), row[4], row[5])
        for row in rows
    ]
    return [device for device in devices if reach in device.connectors]


def listed(database: sqlite3.Connection) -> list[StoredDevice]:
    """Every Device ever seen, the one seen last first."""
    rows = database.execute(
        "SELECT id, name, platform, connectors, last_seen, signed_in_as FROM devices"
        " ORDER BY last_seen DESC"
    ).fetchall()
    return [
        StoredDevice(row[0], row[1], row[2], tuple(json.loads(row[3])), row[4], row[5])
        for row in rows
    ]


def forget(database: sqlite3.Connection, device_id: str) -> bool:
    """The Device signed out: it is no longer listed. False when it never was."""
    with transaction(database):
        gone = database.execute("DELETE FROM devices WHERE id = ?", (device_id,)).rowcount
    return gone > 0


def name_of(database: sqlite3.Connection, device_id: str) -> str | None:
    """The Device's name as it last said, or None for one never seen."""
    found = database.execute("SELECT name FROM devices WHERE id = ?", (device_id,)).fetchone()
    return str(found[0]) if found else None


def platform_of(database: sqlite3.Connection, device_id: str) -> str | None:
    """The Device's platform as it last said, or None for one never seen."""
    found = database.execute("SELECT platform FROM devices WHERE id = ?", (device_id,)).fetchone()
    return str(found[0]) if found else None


def zone_moved(database: sqlite3.Connection, device_id: str, timezone: str, *, now: float) -> bool:
    """Record the zone the Device's clock is in; True when that changed this Device's zone, its
    first zone included."""
    with transaction(database):
        changed = database.execute(
            "UPDATE devices SET timezone = ?, timezone_since = ?"
            " WHERE id = ? AND timezone IS NOT ?",
            (timezone, now, device_id, timezone),
        ).rowcount
    return changed > 0


def website_zone_moved(
    database: sqlite3.Connection, device_id: str, timezone: str, *, now: float
) -> bool:
    """Record the zone a website Device's browser clock is in; True when that changed its zone,
    its first zone included."""
    with transaction(database):
        changed = database.execute(
            "INSERT INTO website_clocks (device_id, timezone, since) VALUES (?, ?, ?)"
            " ON CONFLICT (device_id) DO UPDATE SET timezone = excluded.timezone,"
            " since = excluded.since WHERE website_clocks.timezone IS NOT excluded.timezone",
            (device_id, timezone, now),
        ).rowcount
    return changed > 0


def zone_from(database: sqlite3.Connection, timezone: str) -> str | None:
    """The id of the Device whose own zone changed to `timezone` last; None when none did."""
    found = database.execute(
        "SELECT id FROM devices WHERE timezone = ? ORDER BY timezone_since DESC LIMIT 1",
        (timezone,),
    ).fetchone()
    return str(found[0]) if found else None
