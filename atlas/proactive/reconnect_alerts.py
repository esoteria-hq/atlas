"""Proactive stuck-routine reconnect DM router (Slack / Microsoft Teams) with 24-hour dedupe."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.store import connections, sync_state
from atlas.store.db import transaction
from atlas.store.sync_state import ReconnectAlertChannel

RECONNECT_ALERT_DEDUPE_SECONDS = 86400.0

type ReconnectAlertStatus = Literal[
    "sent",
    "skipped_disabled",
    "skipped_unconnected",
    "deduped",
    "failed",
]
type ReconnectAlertSender = Callable[[str, str, str | None], bool]

_CHANNEL_PROVIDER: dict[Literal["slack", "teams"], str] = {
    "slack": "slack",
    "teams": "microsoft",
}


@dataclass(frozen=True)
class ReconnectAlertRequest:
    """Context describing a stuck routine needing a connector reconnected."""

    routine_id: str
    routine_name: str
    provider: str
    now: float


@dataclass(frozen=True)
class ReconnectAlertOutcome:
    """Result of evaluating and dispatching a stuck-routine reconnect alert."""

    status: ReconnectAlertStatus
    channel: ReconnectAlertChannel
    routine_id: str
    provider: str
    detail: str


def _record_delivery(
    database: sqlite3.Connection,
    outcome: ReconnectAlertOutcome,
    delivered_at: float,
) -> ReconnectAlertOutcome:
    with transaction(database):
        database.execute(
            "INSERT INTO reconnect_alert_deliveries "
            "(routine_id, provider, channel, delivered_at, status, detail) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(routine_id, provider, channel) DO UPDATE SET "
            "delivered_at = excluded.delivered_at, "
            "status = excluded.status, "
            "detail = excluded.detail",
            (
                outcome.routine_id,
                outcome.provider,
                outcome.channel,
                delivered_at,
                outcome.status,
                outcome.detail,
            ),
        )
    return outcome


def _recently_sent(
    database: sqlite3.Connection,
    request: ReconnectAlertRequest,
    channel: Literal["slack", "teams"],
) -> bool:
    existing = database.execute(
        "SELECT delivered_at, status FROM reconnect_alert_deliveries "
        "WHERE routine_id = ? AND provider = ? AND channel = ?",
        (request.routine_id, request.provider, channel),
    ).fetchone()
    return (
        existing is not None
        and str(existing[1]) == "sent"
        and (request.now - float(existing[0])) < RECONNECT_ALERT_DEDUPE_SECONDS
    )


def _channel_connected(database: sqlite3.Connection, channel: Literal["slack", "teams"]) -> bool:
    required_provider = _CHANNEL_PROVIDER[channel]
    return any(
        conn.provider == required_provider and conn.state == "connected"
        for conn in connections.list_connections(database)
    )


def _deliver_via_sender(
    sender: ReconnectAlertSender | None,
    channel: Literal["slack", "teams"],
    message: str,
    target: str | None,
) -> tuple[ReconnectAlertStatus, str]:
    if sender is None:
        return "sent", message
    try:
        delivered = bool(sender(channel, message, target))
    except Exception as exc:  # noqa: BLE001 - caller-supplied sender may fail with any error
        return "failed", f"Alert delivery failed ({type(exc).__name__})."
    return ("sent", message) if delivered else ("failed", "Alert sender declined delivery.")


def dispatch_stuck_routine_reconnect_alert(
    database: sqlite3.Connection,
    request: ReconnectAlertRequest,
    *,
    sender: ReconnectAlertSender | None = None,
) -> ReconnectAlertOutcome:
    """Route a concise reconnect DM to Slack or Teams when enabled, connected, and not deduped."""
    snapshot = sync_state.get_snapshot(database)
    channel = snapshot.reconnect_alert_channel
    if channel == "none":
        return ReconnectAlertOutcome(
            status="skipped_disabled",
            channel="none",
            routine_id=request.routine_id,
            provider=request.provider,
            detail="Reconnect alert routing is disabled.",
        )

    if _recently_sent(database, request, channel):
        return ReconnectAlertOutcome(
            status="deduped",
            channel=channel,
            routine_id=request.routine_id,
            provider=request.provider,
            detail="Reconnect alert already sent within the last 24 hours.",
        )

    if not _channel_connected(database, channel):
        required_provider = _CHANNEL_PROVIDER[channel]
        return _record_delivery(
            database,
            ReconnectAlertOutcome(
                status="skipped_unconnected",
                channel=channel,
                routine_id=request.routine_id,
                provider=request.provider,
                detail=f"Alert channel {channel} requires a connected {required_provider} account.",
            ),
            request.now,
        )

    message = (
        f'Routine "{request.routine_name}" needs {request.provider} reconnected to continue '
        "running. Open Atlas > Connectors to reconnect."
    )
    status, detail = _deliver_via_sender(sender, channel, message, snapshot.reconnect_alert_target)
    return _record_delivery(
        database,
        ReconnectAlertOutcome(
            status=status,
            channel=channel,
            routine_id=request.routine_id,
            provider=request.provider,
            detail=detail,
        ),
        request.now,
    )
