"""Server-authoritative cross-device sync state: read cursors, pins, and alert routing."""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.db import transaction

type PinKind = Literal["session", "library"]
type ReconnectAlertChannel = Literal["none", "slack", "teams"]

_VALID_PIN_KINDS = frozenset({"session", "library"})
_VALID_ALERT_CHANNELS = frozenset({"none", "slack", "teams"})
_PREF_SEEN_BASELINE = "seen_baseline"
_PREF_ALERT_CHANNEL = "reconnect_alert_channel"
_PREF_ALERT_TARGET = "reconnect_alert_target"


@dataclass(frozen=True)
class SyncSnapshot:
    """Authoritative cross-device state returned to clients on connect and after mutations."""

    seen_baseline: float | None
    seen_cursors: dict[str, float]
    pinned_sessions: list[str]
    pinned_library: list[str]
    reconnect_alert_channel: ReconnectAlertChannel
    reconnect_alert_target: str | None


@dataclass(frozen=True)
class ReadCursorUpdate:
    """Parameters for advancing one session's read cursor monotonically."""

    session_id: str
    seen_at: float
    now: float
    last_message_id: str | None = None
    baseline: float | None = None
    device_id: str | None = None


@dataclass(frozen=True)
class PinChange:
    """Parameters for pinning or unpinning a session or library item."""

    kind: PinKind
    item_id: str
    pinned: bool
    now: float
    device_id: str | None = None


def get_snapshot(database: sqlite3.Connection) -> SyncSnapshot:
    """Read the full server-authoritative sync snapshot."""
    prefs = {
        str(row[0]): str(row[1])
        for row in database.execute("SELECT key, value FROM sync_preferences").fetchall()
    }
    raw_baseline = prefs.get(_PREF_SEEN_BASELINE)
    seen_baseline: float | None = None
    if raw_baseline is not None:
        try:
            parsed = float(raw_baseline)
            if math.isfinite(parsed):
                seen_baseline = parsed
        except ValueError:
            seen_baseline = None

    raw_channel = prefs.get(_PREF_ALERT_CHANNEL, "none")
    channel: ReconnectAlertChannel = (
        cast(ReconnectAlertChannel, raw_channel) if raw_channel in _VALID_ALERT_CHANNELS else "none"
    )
    raw_target = prefs.get(_PREF_ALERT_TARGET)
    target = raw_target.strip() if raw_target and raw_target.strip() else None

    seen_cursors = {
        str(row[0]): float(row[1])
        for row in database.execute(
            "SELECT session_id, seen_at FROM session_seen_cursors ORDER BY session_id ASC"
        ).fetchall()
    }

    pinned_sessions: list[str] = []
    pinned_library: list[str] = []
    for kind, item_id in database.execute(
        "SELECT kind, item_id FROM user_pins ORDER BY pinned_at DESC, item_id ASC"
    ).fetchall():
        if kind == "session":
            pinned_sessions.append(str(item_id))
        elif kind == "library":
            pinned_library.append(str(item_id))

    return SyncSnapshot(
        seen_baseline=seen_baseline,
        seen_cursors=seen_cursors,
        pinned_sessions=pinned_sessions,
        pinned_library=pinned_library,
        reconnect_alert_channel=channel,
        reconnect_alert_target=target,
    )


def mark_session_read(
    database: sqlite3.Connection, update: ReadCursorUpdate
) -> tuple[SyncSnapshot, list[str]]:
    """Advance `session_id`'s read cursor monotonically and settle its pending notifications."""
    cleaned_session = update.session_id.strip()
    if not cleaned_session:
        raise ValueError("session_id must not be empty")
    if not math.isfinite(update.seen_at):
        raise ValueError("seen_at must be finite")
    if update.baseline is not None and not math.isfinite(update.baseline):
        raise ValueError("baseline must be finite")

    with transaction(database):
        database.execute(
            "INSERT INTO session_seen_cursors "
            "(session_id, seen_at, last_message_id, updated_at, updated_by_device) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(session_id) DO UPDATE SET "
            "seen_at = CASE "
            "    WHEN excluded.seen_at > session_seen_cursors.seen_at THEN excluded.seen_at "
            "    ELSE session_seen_cursors.seen_at "
            "END, "
            "last_message_id = CASE "
            "    WHEN excluded.seen_at >= session_seen_cursors.seen_at "
            "        AND excluded.last_message_id IS NOT NULL "
            "        THEN excluded.last_message_id "
            "    ELSE COALESCE(session_seen_cursors.last_message_id, excluded.last_message_id) "
            "END, "
            "updated_at = excluded.updated_at, "
            "updated_by_device = CASE "
            "    WHEN excluded.seen_at >= session_seen_cursors.seen_at "
            "        THEN excluded.updated_by_device "
            "    ELSE session_seen_cursors.updated_by_device "
            "END",
            (cleaned_session, update.seen_at, update.last_message_id, update.now, update.device_id),
        )
        if update.baseline is not None:
            database.execute(
                "INSERT OR IGNORE INTO sync_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (_PREF_SEEN_BASELINE, repr(float(update.baseline)), update.now),
            )
        settled_rows = database.execute(
            "SELECT id FROM task_notifications "
            "WHERE session_id = ? AND delivered = 0 "
            "ORDER BY created_at ASC, id ASC",
            (cleaned_session,),
        ).fetchall()
        settled_ids = [str(row[0]) for row in settled_rows]
        if settled_ids:
            database.execute(
                "UPDATE task_notifications SET delivered = 1 "
                "WHERE session_id = ? AND delivered = 0",
                (cleaned_session,),
            )
    return get_snapshot(database), settled_ids


def set_pin(database: sqlite3.Connection, change: PinChange) -> SyncSnapshot:
    """Pin or unpin a session or library item across all connected devices."""
    if change.kind not in _VALID_PIN_KINDS:
        raise ValueError(f"Unsupported pin kind: {change.kind!r}")
    cleaned_item = change.item_id.strip()
    if not cleaned_item:
        raise ValueError("item_id must not be empty")

    with transaction(database):
        if change.pinned:
            database.execute(
                "INSERT INTO user_pins (kind, item_id, pinned_at, updated_by_device) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(kind, item_id) DO UPDATE SET "
                "pinned_at = excluded.pinned_at, "
                "updated_by_device = excluded.updated_by_device",
                (change.kind, cleaned_item, change.now, change.device_id),
            )
        else:
            database.execute(
                "DELETE FROM user_pins WHERE kind = ? AND item_id = ?",
                (change.kind, cleaned_item),
            )
    return get_snapshot(database)


def set_reconnect_alert_routing(
    database: sqlite3.Connection,
    channel: ReconnectAlertChannel,
    target: str | None,
    *,
    now: float,
) -> SyncSnapshot:
    """Persist the user's preferred Shared channel for stuck-routine reconnect alerts."""
    if channel not in _VALID_ALERT_CHANNELS:
        raise ValueError(f"Unsupported reconnect alert channel: {channel!r}")
    cleaned_target = target.strip() if target is not None else ""

    with transaction(database):
        database.execute(
            "INSERT INTO sync_preferences (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET "
            "value = excluded.value, updated_at = excluded.updated_at",
            (_PREF_ALERT_CHANNEL, channel, now),
        )
        if cleaned_target:
            database.execute(
                "INSERT INTO sync_preferences (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET "
                "value = excluded.value, updated_at = excluded.updated_at",
                (_PREF_ALERT_TARGET, cleaned_target, now),
            )
        else:
            database.execute(
                "DELETE FROM sync_preferences WHERE key = ?",
                (_PREF_ALERT_TARGET,),
            )
    return get_snapshot(database)


def is_session_read_after(database: sqlite3.Connection, session_id: str, created_at: float) -> bool:
    """Return True when `session_id` already has a read cursor at or after `created_at`."""
    row = database.execute(
        "SELECT seen_at FROM session_seen_cursors WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return row is not None and float(row[0]) >= created_at
