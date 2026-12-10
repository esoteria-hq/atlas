"""Authenticated HTTP endpoints for the global emergency stop and rolling spend caps."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import Body, FastAPI
from pydantic import BaseModel, ConfigDict

from atlas.store import emergency_stop, spend_limits


class _EmergencyStopRequest(BaseModel):
    """Optional metadata supplied when engaging the global emergency stop."""

    model_config = ConfigDict(extra="forbid")
    reason: str = ""
    engaged_by: str = "api"


class _SpendCapSummary(BaseModel):
    """Rolling hourly and daily spend totals alongside configured caps."""

    model_config = ConfigDict(extra="forbid")
    hourly_spent_usd: float
    hourly_cap_usd: float | None
    daily_spent_usd: float
    daily_cap_usd: float | None


class _EmergencyStopResponse(BaseModel):
    """Current emergency stop state, cancellation counts, and rolling spend summary."""

    model_config = ConfigDict(extra="forbid")
    active: bool
    reason: str
    engaged_at: float | None
    engaged_by: str
    released_at: float | None
    stopped_tasks: int = 0
    stopped_live_runs: int = 0
    spend: _SpendCapSummary


def add_emergency_stop_routes(
    app: FastAPI,
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
    stop_live_runs: Callable[[], int],
) -> None:
    """Register `GET`, `POST`, and `DELETE /emergency-stop` behind profile token auth."""

    def _summary(
        state: emergency_stop.EmergencyStopState,
        *,
        now: float,
        stopped_tasks: int = 0,
        stopped_live_runs: int = 0,
    ) -> _EmergencyStopResponse:
        snap = spend_limits.snapshot(database, now=now)
        return _EmergencyStopResponse(
            active=state.active,
            reason=state.reason,
            engaged_at=state.engaged_at,
            engaged_by=state.engaged_by,
            released_at=state.released_at,
            stopped_tasks=stopped_tasks,
            stopped_live_runs=stopped_live_runs,
            spend=_SpendCapSummary(
                hourly_spent_usd=snap.hourly_spent_usd,
                hourly_cap_usd=snap.hourly_cap_usd,
                daily_spent_usd=snap.daily_spent_usd,
                daily_cap_usd=snap.daily_cap_usd,
            ),
        )

    @app.get("/emergency-stop")
    async def get_emergency_stop() -> _EmergencyStopResponse:
        now = clock().timestamp()
        return _summary(emergency_stop.status(database), now=now)

    @app.post("/emergency-stop")
    async def engage_emergency_stop(
        payload: Annotated[_EmergencyStopRequest | None, Body()] = None,
    ) -> _EmergencyStopResponse:
        now = clock().timestamp()
        request = payload or _EmergencyStopRequest()
        state, stopped_ids = emergency_stop.engage(
            database,
            reason=request.reason,
            engaged_by=request.engaged_by or "api",
            now=now,
        )
        live_stopped = stop_live_runs()
        return _summary(
            state,
            now=now,
            stopped_tasks=len(stopped_ids),
            stopped_live_runs=live_stopped,
        )

    @app.delete("/emergency-stop")
    async def release_emergency_stop() -> _EmergencyStopResponse:
        now = clock().timestamp()
        state = emergency_stop.release(database, now=now)
        return _summary(state, now=now)
