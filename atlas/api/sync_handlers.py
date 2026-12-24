"""Cross-device sync /ws RPC handlers (`sync.state`, `sync.mark_read`, `sync.set_pin`,
`sync.set_reconnect_alerts`)."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.sync import (
    NotificationDismissedPayload,
    SyncChangedPayload,
    SyncMarkReadParams,
    SyncSetPinParams,
    SyncSetReconnectAlertsParams,
    SyncStateParams,
    SyncStateResult,
)
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import sync_state
from atlas.store.sync_state import PinChange, ReadCursorUpdate, SyncSnapshot

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _to_sync_result(snapshot: SyncSnapshot) -> SyncStateResult:
    return SyncStateResult(
        seen_baseline=snapshot.seen_baseline,
        seen_cursors=dict(snapshot.seen_cursors),
        pinned_sessions=list(snapshot.pinned_sessions),
        pinned_library=list(snapshot.pinned_library),
        reconnect_alert_channel=snapshot.reconnect_alert_channel,
        reconnect_alert_target=snapshot.reconnect_alert_target,
    )


def _broadcast_sync(
    connection: RpcConnection, state: SyncStateResult, source_device_id: str | None
) -> None:
    after_the_answer(
        partial(
            connection.sessions.tell_every_client,
            SyncChangedPayload(state=state, source_device_id=source_device_id),
        )
    )


async def _sync_state(connection: RpcConnection, _params: SyncStateParams) -> SyncStateResult:
    return _to_sync_result(sync_state.get_snapshot(connection.database))


async def _sync_mark_read(connection: RpcConnection, params: SyncMarkReadParams) -> SyncStateResult:
    try:
        outcome = sync_state.mark_session_read(
            connection.database,
            ReadCursorUpdate(
                session_id=params.session_id,
                seen_at=params.seen_at,
                now=connection.now(),
                last_message_id=params.last_message_id,
                baseline=params.baseline,
                device_id=params.device_id,
            ),
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    state = _to_sync_result(outcome.snapshot)
    _broadcast_sync(connection, state, params.device_id)
    after_the_answer(
        partial(
            connection.sessions.tell_every_client,
            NotificationDismissedPayload(
                notification_ids=outcome.settled_notification_ids,
                session_ids=outcome.dismissed_session_ids,
                execution_ids=outcome.dismissed_execution_ids,
                reason="session_read",
            ),
        )
    )
    if outcome.marked_briefs_read:
        after_the_answer(partial(connection.sessions.invalidate_pages, "documents"))
    return state


async def _sync_set_pin(connection: RpcConnection, params: SyncSetPinParams) -> SyncStateResult:
    try:
        snapshot = sync_state.set_pin(
            connection.database,
            PinChange(
                kind=params.kind,
                item_id=params.item_id,
                pinned=params.pinned,
                now=connection.now(),
                device_id=params.device_id,
            ),
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    state = _to_sync_result(snapshot)
    _broadcast_sync(connection, state, params.device_id)
    return state


async def _sync_set_reconnect_alerts(
    connection: RpcConnection, params: SyncSetReconnectAlertsParams
) -> SyncStateResult:
    try:
        snapshot = sync_state.set_reconnect_alert_routing(
            connection.database,
            params.channel,
            params.target,
            now=connection.now(),
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    state = _to_sync_result(snapshot)
    _broadcast_sync(connection, state, params.device_id)
    return state


SYNC_ANSWERS = (
    rpc("sync.state", _sync_state, "Read the server-authoritative cross-device sync snapshot."),
    rpc(
        "sync.mark_read",
        _sync_mark_read,
        "Advance a session's read cursor monotonically and settle its pending notifications.",
    ),
    rpc(
        "sync.set_pin",
        _sync_set_pin,
        "Pin or unpin a session or library item across all connected devices.",
    ),
    rpc(
        "sync.set_reconnect_alerts",
        _sync_set_reconnect_alerts,
        "Configure external Slack or Teams routing for stuck-routine reconnect alerts.",
    ),
)
