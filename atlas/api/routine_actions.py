"""Routine mute and pause/delete reason wrappers around the core routine transitions."""

import sqlite3
from collections.abc import Collection

from atlas.api import routines, teammate_routines
from atlas.api.contracts.routines import (
    RoutineActionParams,
    RoutineActionResult,
    RoutineAutomation,
    RoutineOrigin,
    RoutineStuck,
    RoutineView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.store import routine_automation, routine_stuck
from atlas.store import routines as store_routines


def stuck_view(connection: sqlite3.Connection, routine_id: str) -> RoutineStuck | None:
    """The routine's stuck state formatted for RoutineView, or None when not stuck."""
    stuck = routine_stuck.find(connection, routine_id)
    if stuck is None:
        return None
    return RoutineStuck(
        reason=stuck.reason,
        fix=stuck.fix,
        connector=stuck.connector,
        question=stuck.question,
    )


def automation_view(connection: sqlite3.Connection, routine_id: str) -> RoutineAutomation | None:
    """The routine's automation state with origins formatted for RoutineView, or None."""
    automation = routine_automation.find(connection, routine_id)
    if automation is None:
        return None
    return RoutineAutomation.model_validate(automation).model_copy(
        update={
            "origins": [
                RoutineOrigin.model_validate(origin)
                for origin in routine_automation.origins(connection, routine_id)
            ]
        }
    )


async def set_routine(
    connection: routines.Connection,
    params: RoutineActionParams,
    *,
    keeping: Collection[str] = (),
) -> RoutineActionResult:
    """Pause or resume a routine, saving or clearing its stop reason around `routines.change`."""
    result = await routines.change(connection, params, keeping=keeping)
    if result.accepted:
        now = connection.accounts.clock().timestamp()
        if params.enabled is False:
            store_routines.set_stop_reason(
                connection.database, params.routine_id, params.stop_reason, params.stop_note, now
            )
        elif params.enabled is True:
            store_routines.set_stop_reason(connection.database, params.routine_id, None, None, now)
        teammate_routines.notify_routine_changed(connection, connection.database, params.routine_id)
    return result


async def mute_routine(connection: routines.Connection, params: RoutineActionParams) -> RoutineView:
    """Mute or unmute a routine's normal Home delivery without pausing its runs."""
    if params.muted is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Provide whether to mute the routine.")
    now = connection.accounts.clock().timestamp()
    updated = store_routines.set_muted(
        connection.database, params.routine_id, muted=params.muted, now=now
    )
    if updated is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That routine no longer exists.")
    teammate_routines.notify_routine_changed(
        connection, connection.database, updated.id, teammate_ids=(updated.teammate_id,)
    )
    return routines.shown(connection.database, updated, now=now)
