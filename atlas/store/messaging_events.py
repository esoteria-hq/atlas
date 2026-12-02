"""Durable account-bound messaging evidence deduplicates replays and retains delivery progress.
Forget everything empties what each text said and keeps the rest (`FORGETTING`)."""

import hashlib
import json
import math
import sqlite3
from collections.abc import Mapping
from typing import Any

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

type Json = dict[str, Any]
_PROVIDERS = frozenset({"twilio", "whatsapp_business"})
_DIRECTIONS = frozenset({"inbound", "outbound", "status"})
_PROGRESS = {
    "accepted": 0,
    "scheduled": 0,
    "queued": 1,
    "sending": 2,
    "sent": 3,
    "delivered": 4,
    "read": 5,
}
_FAILED = frozenset({"failed", "undelivered", "canceled", "cancelled"})
_COLUMNS = (
    "provider,message_id,direction,status,from_address,to_address,account_sid,"
    "provider_time,received_at,body,error,num_media"
)


def record(database: sqlite3.Connection, connection_id: str, event: Mapping[str, object]) -> bool:
    """Keep one verified normalized event; transactions nest so a callback batch can be atomic.

    The caller verifies provider proof and asset ownership. Missing status addresses require an
    accepted outbound record of this exact connection/message. Provider time never advances
    beyond reception time, and reception time never substitutes for missing provider time.
    """
    provider = _text(event, "provider", maximum=30)
    direction = _text(event, "direction", maximum=20)
    message = _text(event, "message_id", maximum=512)
    status = _text(event, "status", maximum=64)
    if provider not in _PROVIDERS or direction not in _DIRECTIONS or not message or not status:
        raise ValueError("Give a supported normalized messaging event.")
    current = database.execute(
        "SELECT provider FROM connections WHERE id=?", (connection_id,)
    ).fetchone()
    if current is None or current[0] != provider:
        raise ValueError("The messaging event does not belong to this connection.")
    source, target = _text(event, "from", maximum=256), _text(event, "to", maximum=256)
    if direction == "status" and (not source or not target):
        accepted = outbound(database, connection_id, message)
        if accepted is not None:
            source, target = str(accepted["from"]), str(accepted["to"])
    if not source or not target:
        raise ValueError("The messaging event needs verified sender and recipient addresses.")
    received = _time(event.get("received_at"))
    if received is None:
        raise ValueError("The messaging event needs its reception time.")
    provider_time = _time(event.get("provider_time"))
    provider_time = min(provider_time, received) if provider_time is not None else None
    media = event.get("num_media", 0)
    if not isinstance(media, int) or isinstance(media, bool) or not 0 <= media <= 1000:
        raise ValueError("The messaging media count is invalid.")
    account = _text(event, "account_sid", maximum=256)
    body, error = _text(event, "body", maximum=262144), _text(event, "error", maximum=4000)
    external_id = _text(event, "event_id", maximum=512)
    identity = [provider, message, direction, status, external_id]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    with transaction(database):
        inserted = database.execute(
            "INSERT OR IGNORE INTO messaging_events(connection_id,event_key," + _COLUMNS + ")"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                connection_id,
                key,
                provider,
                message,
                direction,
                status,
                source,
                target,
                account,
                provider_time,
                received,
                body,
                error,
                media,
            ),
        ).rowcount
    return bool(inserted)


def list_events(
    database: sqlite3.Connection,
    connection_id: str,
    *,
    message_id: str | None = None,
    direction: str | None = None,
    since: float | None = None,
    limit: int = 25,
) -> list[Json]:
    """Newest received evidence first, scoped to one connection and a bounded requested page."""
    if isinstance(limit, bool) or not 1 <= limit <= 50:
        raise ValueError("Choose between 1 and 50 messaging events.")
    clauses = ["connection_id=?"]
    values: list[object] = [connection_id]
    if message_id is not None:
        clauses.append("message_id=?")
        values.append(message_id)
    if direction is not None:
        if direction not in _DIRECTIONS:
            raise ValueError("Choose inbound, outbound or status events.")
        clauses.append("direction=?")
        values.append(direction)
    if since is not None:
        since = _time(since)
        if since is None:
            raise ValueError("Give a nonnegative Unix time.")
        clauses.append("received_at>=?")
        values.append(since)
    rows = database.execute(
        "SELECT "
        + _COLUMNS
        + " FROM messaging_events WHERE "
        + " AND ".join(clauses)
        + " ORDER BY received_at DESC,id DESC LIMIT ?",
        (*values, limit),
    ).fetchall()
    return [_event(row) for row in rows]


def delivery_status(
    database: sqlite3.Connection, connection_id: str, message_id: str
) -> str | None:
    """Delivered/read never regress; otherwise retain terminal failure or the furthest progress."""
    rows = database.execute(
        "SELECT status FROM messaging_events WHERE connection_id=? AND message_id=?"
        " AND direction IN ('outbound','status') ORDER BY id",
        (connection_id, message_id),
    ).fetchall()
    statuses = [str(row[0]) for row in rows]
    successful = [status for status in statuses if _PROGRESS.get(status, -1) >= 4]
    if successful:
        return max(successful, key=lambda status: _PROGRESS[status])
    failures = [status for status in statuses if status in _FAILED]
    if failures:
        return failures[-1]
    progress = [status for status in statuses if status in _PROGRESS]
    return (
        max(progress, key=lambda status: _PROGRESS[status])
        if progress
        else (statuses[-1] if statuses else None)
    )


def outbound(database: sqlite3.Connection, connection_id: str, message_id: str) -> Json | None:
    """Return an accepted outbound receipt, never a callback's self-asserted sender binding."""
    row = database.execute(
        "SELECT " + _COLUMNS + " FROM messaging_events WHERE connection_id=?"
        " AND message_id=? AND direction='outbound' ORDER BY id LIMIT 1",
        (connection_id, message_id),
    ).fetchone()
    return _event(row) if row is not None else None


def last_inbound(
    database: sqlite3.Connection, connection_id: str, *, from_address: str | None = None
) -> float | None:
    """Use verified provider time only; replay reception cannot reopen a messaging send window."""
    if from_address is None:
        row = database.execute(
            "SELECT max(provider_time) FROM messaging_events WHERE connection_id=?"
            " AND direction='inbound'",
            (connection_id,),
        ).fetchone()
    else:
        row = database.execute(
            "SELECT max(provider_time) FROM messaging_events WHERE connection_id=?"
            " AND direction='inbound' AND from_address=?",
            (connection_id, from_address),
        ).fetchone()
    return float(row[0]) if row is not None and row[0] is not None else None


def forget_bodies(database: sqlite3.Connection) -> None:
    """Forget what every text said: the user's Forget everything. Its id, addresses and delivery
    status stay, so a replayed webhook is still refused and a sent text's progress still reads."""
    with transaction(database):
        database.execute("UPDATE messaging_events SET body='' WHERE body<>''")


FORGETTING = (
    Step(
        "messaging texts",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_bodies(forgetting.database),
    ),
)


def _event(row: tuple[Any, ...]) -> Json:
    data: Json = dict(zip(_COLUMNS.split(","), row, strict=True))
    data["from"], data["to"] = data.pop("from_address"), data.pop("to_address")
    return data


def _text(event: Mapping[str, object], name: str, *, maximum: int) -> str:
    value = event.get(name, "")
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError(f"The messaging event's {name} is invalid.")
    return value


def _time(value: object) -> float | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError("Give a nonnegative finite Unix time.")
    return float(value)
