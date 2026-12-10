"""Settings › Safety & spend over `/ws`: emergency stop/resume and rolling USD spend caps."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import ValidationError

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.safety import (
    SafetyEmergencyResumeParams,
    SafetyEmergencyStopParams,
    SafetyEmergencyStopResult,
    SafetyReadParams,
    SafetySetSpendCapsParams,
    SafetyState,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import emergency_stop, spend_limits

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _state(connection: RpcConnection, *, now: float) -> SafetyState:
    stop = emergency_stop.status(connection.database)
    snap = spend_limits.snapshot(connection.database, now=now)
    return SafetyState(
        active=stop.active,
        reason=stop.reason,
        engaged_at=stop.engaged_at,
        engaged_by=stop.engaged_by,
        released_at=stop.released_at,
        hourly_spent_usd=snap.hourly_spent_usd,
        hourly_cap_usd=snap.hourly_cap_usd,
        daily_spent_usd=snap.daily_spent_usd,
        daily_cap_usd=snap.daily_cap_usd,
    )


async def _read(connection: RpcConnection, _: SafetyReadParams) -> SafetyState:
    return _state(connection, now=connection.now())


async def _engage(
    connection: RpcConnection, params: SafetyEmergencyStopParams
) -> SafetyEmergencyStopResult:
    now = connection.now()
    stop, stopped_ids = emergency_stop.engage(
        connection.database,
        reason=params.reason.strip(),
        engaged_by="desktop",
        now=now,
    )
    live_stopped = connection.agent.stop_all()
    snap = spend_limits.snapshot(connection.database, now=now)
    return SafetyEmergencyStopResult(
        active=stop.active,
        reason=stop.reason,
        engaged_at=stop.engaged_at,
        engaged_by=stop.engaged_by,
        released_at=stop.released_at,
        hourly_spent_usd=snap.hourly_spent_usd,
        hourly_cap_usd=snap.hourly_cap_usd,
        daily_spent_usd=snap.daily_spent_usd,
        daily_cap_usd=snap.daily_cap_usd,
        stopped_tasks=len(stopped_ids),
        stopped_live_runs=live_stopped,
    )


async def _resume(connection: RpcConnection, _: SafetyEmergencyResumeParams) -> SafetyState:
    now = connection.now()
    emergency_stop.release(connection.database, now=now)
    return _state(connection, now=now)


async def _set_spend_caps(
    connection: RpcConnection, params: SafetySetSpendCapsParams
) -> SafetyState:
    try:
        spend_limits.save_caps(
            hourly_cap_usd=params.hourly_cap_usd,
            daily_cap_usd=params.daily_cap_usd,
        )
    except (ValueError, ValidationError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return _state(connection, now=connection.now())


SAFETY_ANSWERS = (
    rpc(
        "safety.read",
        _read,
        "Read emergency stop state and rolling hourly and daily USD spend against configured caps.",
    ),
    rpc(
        "safety.emergency_stop",
        _engage,
        "Engage the global emergency stop and cancel active tasks and live runs.",
    ),
    rpc(
        "safety.emergency_resume",
        _resume,
        "Release the global emergency stop so Atlas can run again.",
    ),
    rpc(
        "safety.set_spend_caps",
        _set_spend_caps,
        "Save rolling hourly and daily USD spend caps in the profile configuration.",
    ),
)
