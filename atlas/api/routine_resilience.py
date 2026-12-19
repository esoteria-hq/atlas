"""RPC handlers for routine pre-flight checks, source resilience status, and self-deletion."""

import sqlite3
from typing import Protocol

from atlas.api.contracts.routine_resilience import (
    PreflightBlocker,
    PreflightRequest,
    PreflightResult,
    RoutineResilienceResult,
    RoutineResilienceStatusParams,
    RoutineSelfDeleteParams,
    RoutineSelfDeleteResult,
    SourceHealthView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness.agent import Clock
from atlas.proactive import routine_resilience
from atlas.store import routines


class _ResilienceAccounts(Protocol):
    @property
    def clock(self) -> Clock: ...


class _ResilienceConnection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> _ResilienceAccounts: ...


async def preflight(connection: _ResilienceConnection, params: PreflightRequest) -> PreflightResult:
    """Check connectors and local Mac readiness before saving or running a routine."""
    report = routine_resilience.preflight_check(
        connection.database,
        params.instruction,
        params.declared_sources,
        local_mac_connected=params.local_mac_connected,
    )
    return PreflightResult(
        ready=report.ready,
        missing_connectors=list(report.missing_connectors),
        needs_local_device=report.needs_local_device,
        blockers=[
            PreflightBlocker(
                kind=issue.kind,
                connector_id=issue.connector_id,
                label=issue.label,
                message=issue.message,
            )
            for issue in report.issues
        ],
        warnings=list(report.warnings),
    )


async def resilience_status(
    connection: _ResilienceConnection, params: RoutineResilienceStatusParams
) -> RoutineResilienceResult:
    """Return per-source health, isolation, reconnect, and auto-pause state for one routine."""
    found = routines.find(connection.database, params.routine_id)
    if found is None or found.deleted:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That routine no longer exists.")
    now = connection.accounts.clock().timestamp()
    records = routine_resilience.list_source_health(connection.database, params.routine_id, now=now)
    source_keys = [record.source_key for record in records]
    active, isolated = routine_resilience.healthy_sources(
        connection.database, params.routine_id, source_keys, now=now
    )
    auto_pause = any(record.status == "paused_recommended" for record in records)
    needs_reconnect = any(record.status == "needs_reconnect" for record in records)
    return RoutineResilienceResult(
        routine_id=params.routine_id,
        auto_pause_recommended=auto_pause,
        pause_notice=routine_resilience.AUTO_PAUSE_NOTICE if auto_pause else "",
        needs_reconnect=needs_reconnect,
        active_sources=active,
        isolated_sources=isolated,
        sources=[
            SourceHealthView(
                source_key=record.source_key,
                status=record.status,
                consecutive_blocks=record.consecutive_blocks,
                consecutive_transient=record.consecutive_transient,
                backoff_until=record.backoff_until,
                isolated_reason=record.isolated_reason or None,
                last_error=record.last_error,
                updated_at=record.updated_at,
            )
            for record in records
        ],
    )


async def self_delete(
    connection: _ResilienceConnection, params: RoutineSelfDeleteParams
) -> RoutineSelfDeleteResult:
    """Cleanly stop and soft-delete an ephemeral routine."""
    found = routines.find(connection.database, params.routine_id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That routine no longer exists.")
    now = connection.accounts.clock().timestamp()
    outcome = routine_resilience.self_delete_routine(
        connection.database,
        params.routine_id,
        reason=params.reason,
        now=now,
    )
    return RoutineSelfDeleteResult(
        routine_id=outcome.routine_id,
        deleted=outcome.deleted,
        already_deleted=outcome.already_deleted,
        reason=outcome.reason,
        deleted_at=outcome.deleted_at,
    )


ROUTINE_RESILIENCE_ANSWERS = (
    rpc(
        "routine.preflight",
        preflight,
        "Check connectors and local Mac readiness before saving or running a routine.",
    ),
    rpc(
        "routine.resilience_status",
        resilience_status,
        "Read per-source health, backoff, isolation, and auto-pause status for a routine.",
    ),
    rpc(
        "routine.self_delete",
        self_delete,
        "Cleanly retire and delete an ephemeral routine once its watch or goal finishes.",
    ),
)
