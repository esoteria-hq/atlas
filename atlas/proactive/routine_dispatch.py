"""Rate-capped routine dispatch wrapping `scheduler.enqueue` and `scheduler.tick`."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from atlas.config import execution_policy, rep_timezone
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.proactive.schedules import next_run, starts_at
from atlas.store import missed_runs, routine_rate_limit, routines, tasks
from atlas.store.db import transaction


@dataclass(frozen=True)
class EnqueueOptions:
    """Optional scheduling metadata and rate-cap overrides for `enqueue`."""

    occurrence: str | None = None
    payload: Mapping[str, object] | None = None
    change: str | None = None
    dry_run: bool = False
    limit: int | None = None


def enqueue(
    agent: Agent,
    database: sqlite3.Connection,
    routine: routines.Routine,
    now: float,
    options: EnqueueOptions | None = None,
) -> scheduler.Admission:
    """Enforce the per-profile rolling hourly run rate cap before delegating to
    `scheduler.enqueue`; dry runs remain unthrottled so previews stay available."""
    opts = options or EnqueueOptions()
    if (
        not opts.dry_run
        and not routine_rate_limit.check(database, now=now, limit=opts.limit).allowed
    ):
        return scheduler.Admission("saturated")
    return scheduler.enqueue(
        agent,
        database,
        routine,
        now,
        occurrence=opts.occurrence,
        payload=opts.payload,
        change=opts.change,
        dry_run=opts.dry_run,
    )


def tick(
    agent: Agent,
    database: sqlite3.Connection,
    now: float,
    *,
    limit: int | None = None,
) -> None:
    """Run due routines while enforcing the per-profile rolling hourly routine run rate cap.

    When all currently due routines fit within the remaining hourly allowance, delegates directly
    to `scheduler.tick`. When a burst would exceed the cap, admits only the longest-overdue
    routines up to the remaining allowance and leaves the rest due for later ticks.
    """
    status = routine_rate_limit.check(database, now=now, limit=limit)
    if not status.allowed:
        return
    remaining = status.max_runs_per_hour - status.runs_last_hour
    zone = rep_timezone()
    due = _due_routines(database, now, zone)
    if len(due) <= remaining:
        scheduler.tick(agent, database, now)
        return
    admitted = 0
    for routine in due:
        if admitted >= remaining:
            break
        if _dispatch_due_routine(agent, database, routine, now, limit=limit):
            admitted += 1


def _due_routines(
    database: sqlite3.Connection, now: float, zone: ZoneInfo | None
) -> list[routines.Routine]:
    synced = [
        _keeping_clock(database, saved, zone.key, now) if zone else saved
        for saved in routines.list_routines(database)
    ]
    due_first = sorted(synced, key=lambda r: r.next_at or math.inf)
    return [
        routine
        for routine in due_first
        if routine.enabled
        and routine.next_at is not None
        and (start := starts_at(routine)) is not None
        and start <= now
        and not _is_check(database, routine.id)
    ]


def _skip_missed(
    database: sqlite3.Connection,
    routine: routines.Routine,
    slot: float,
    occurrence: str,
    now: float,
) -> None:
    full = tasks.queued_count(database) >= execution_policy().queued_tasks
    reason = "The task queue is full." if full else "The occurrence is outside its catch-up window."
    routines.skip(database, routine.id, slot, occurrence, reason)
    missed_runs.tell(database, routine, slot, missed_runs.FULL if full else missed_runs.LATE, now)


def _dispatch_due_routine(
    agent: Agent,
    database: sqlite3.Connection,
    routine: routines.Routine,
    now: float,
    *,
    limit: int | None,
) -> bool:
    start = starts_at(routine)
    if not routine.enabled or routine.next_at is None or start is None or start > now:
        return False
    with transaction(database):
        slot = routine.next_at
        occurrence = f"scheduled:{slot}"
        admitted = False
        if routine.schedule and now - max(slot, start) > routine.max_delay_seconds:
            _skip_missed(database, routine, slot, occurrence, now)
        else:
            if not routine_rate_limit.check(database, now=now, limit=limit).allowed:
                return False
            result = scheduler.enqueue(agent, database, routine, slot, occurrence=occurrence)
            if result.status == "started":
                admitted = True
            elif result.status == "running":
                if routine.schedule is None:
                    return False
                routines.skip(
                    database,
                    routine.id,
                    slot,
                    occurrence,
                    "The previous occurrence is still active.",
                )
            elif result.status == "saturated" or (
                result.status == "off" and routine.schedule is None
            ):
                return False
        next_at = (
            next_run(routine.schedule, routine.timezone, max(now, slot))
            if routine.schedule
            else None
        )
        routines.advance(database, routine.id, next_at)
    return admitted


def _is_check(database: sqlite3.Connection, routine_id: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM open_item_checks WHERE routine_id=?", (routine_id,)
        ).fetchone()
        is not None
    )


def _keeping_clock(
    database: sqlite3.Connection, routine: routines.Routine, zone: str, now: float
) -> routines.Routine:
    if not routine.follows_rep or routine.timezone == zone:
        return routine
    next_at = routine.next_at
    if routine.schedule and next_at is not None:
        next_at = next_run(routine.schedule, zone, now)
    routines.keep_clock(database, routine.id, zone, next_at)
    return replace(routine, timezone=zone, next_at=next_at)
