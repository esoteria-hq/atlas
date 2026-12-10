"""Per-profile rolling hourly routine run rate cap to prevent runaway burst loops."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

from atlas import config_file, paths

DEFAULT_MAX_RUNS_PER_HOUR = 30
ENV_MAX_RUNS_PER_HOUR = "ATLAS_MAX_ROUTINE_RUNS_PER_HOUR"
WINDOW_SECONDS = 3600.0


@dataclass(frozen=True)
class RoutineRateStatus:
    """Rolling 1-hour routine run count against the profile's hourly rate cap."""

    runs_last_hour: int
    max_runs_per_hour: int
    allowed: bool
    resets_at: float | None


def max_runs_per_hour(*, limit: int | None = None) -> int:
    """Resolve the active hourly cap: explicit `limit`, else env `ATLAS_MAX_ROUTINE_RUNS_PER_HOUR`,
    else profile config `routines.max_runs_per_hour`, else `DEFAULT_MAX_RUNS_PER_HOUR`."""
    if limit is not None:
        return max(1, limit)
    env_raw = os.environ.get(ENV_MAX_RUNS_PER_HOUR, "").strip()
    if env_raw:
        try:
            parsed = int(env_raw)
        except ValueError:
            parsed = 0
        if parsed > 0:
            return parsed
    section = config_file.section(config_file.load(paths.config_file()), "routines")
    configured = section.get("max_runs_per_hour")
    if isinstance(configured, int) and not isinstance(configured, bool) and configured > 0:
        return configured
    return DEFAULT_MAX_RUNS_PER_HOUR


def check(
    database: sqlite3.Connection,
    *,
    now: float,
    limit: int | None = None,
) -> RoutineRateStatus:
    """Evaluate whether another routine run may start at `now` under the rolling hourly cap.

    Counts admitted non-dry-run rows in `routine_runs` with `scheduled_at > now - 3600.0`.
    """
    cap = max_runs_per_hour(limit=limit)
    window_start = now - WINDOW_SECONDS
    rows = database.execute(
        "SELECT scheduled_at FROM routine_runs "
        "WHERE task_id IS NOT NULL "
        "AND occurrence NOT LIKE 'dry_run:%' "
        "AND scheduled_at > ? "
        "ORDER BY scheduled_at ASC",
        (window_start,),
    ).fetchall()
    timestamps = [float(row[0]) for row in rows]
    count = len(timestamps)
    allowed = count < cap
    if allowed:
        resets_at = None
    else:
        excess_index = count - cap
        resets_at = timestamps[excess_index] + WINDOW_SECONDS
    return RoutineRateStatus(
        runs_last_hour=count,
        max_runs_per_hour=cap,
        allowed=allowed,
        resets_at=resets_at,
    )
