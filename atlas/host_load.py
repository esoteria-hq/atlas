"""Lightweight host load monitoring and background concurrency budgeting.

Keeps interactive chats and voice Compose responsive even when the host machine is busy by
reserving interactive worker slots and smoothly throttling background tasks under high CPU,
memory, or event-loop pressure. Never spawns subprocesses or raises on unsupported platforms.
"""

import os
import time
from contextlib import suppress
from pathlib import Path
from typing import Literal

type Pressure = Literal["normal", "elevated", "high"]

INTERACTIVE_TRIGGERS = frozenset(("chat", "compose"))
RESERVED_INTERACTIVE = 2
HUMAN_WAKE_BURST = 1
HUMAN_WAKE_PRIORITY_ENABLED = True

_ELEVATED_LOAD_RATIO = 1.25
_HIGH_LOAD_RATIO = 2.0
_ELEVATED_AVAIL_MEM = 0.15
_HIGH_AVAIL_MEM = 0.08
_ELEVATED_LOOP_LAG = 0.25
_HIGH_LOOP_LAG = 0.75

_CACHE_SECONDS = 2.0
_LAG_TTL_SECONDS = 15.0

_cached_at: float = 0.0
_cached_pressure: Pressure = "normal"
_recent_lag: float = 0.0
_recent_lag_at: float = 0.0


def record_loop_lag(lag_seconds: float, *, now: float | None = None) -> None:
    """Record a recent asyncio event-loop stall so background admissions can back off briefly."""
    global _recent_lag, _recent_lag_at, _cached_at
    at = time.monotonic() if now is None else now  # real clock: cache freshness
    _recent_lag = max(0.0, lag_seconds)
    _recent_lag_at = at
    _cached_at = 0.0


def _active_loop_lag(now: float) -> float:
    if now - _recent_lag_at > _LAG_TTL_SECONDS:
        return 0.0
    return _recent_lag


def _cpu_load_ratio() -> float | None:
    getloadavg = getattr(os, "getloadavg", None)
    if getloadavg is None:
        return None
    with suppress(OSError):
        one_min = getloadavg()[0]
        cores = max(1, os.cpu_count() or 1)
        return one_min / cores
    return None


def _avail_mem_ratio() -> float | None:
    meminfo = Path("/proc/meminfo")
    if not meminfo.is_file():
        return None
    with suppress(OSError, ValueError):
        total = available = None
        for line in meminfo.read_text(encoding="ascii", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                available = int(line.split()[1])
            if total is not None and available is not None:
                break
        if total and available is not None:
            return max(0.0, min(1.0, available / total))
    return None


def classify(
    *,
    load_ratio: float | None,
    avail_mem_ratio: float | None,
    loop_lag: float,
) -> Pressure:
    """Classify host pressure into normal, elevated, or high from normalized signals."""
    if (
        (load_ratio is not None and load_ratio >= _HIGH_LOAD_RATIO)
        or (avail_mem_ratio is not None and avail_mem_ratio < _HIGH_AVAIL_MEM)
        or loop_lag >= _HIGH_LOOP_LAG
    ):
        return "high"
    if (
        (load_ratio is not None and load_ratio >= _ELEVATED_LOAD_RATIO)
        or (avail_mem_ratio is not None and avail_mem_ratio < _ELEVATED_AVAIL_MEM)
        or loop_lag >= _ELEVATED_LOOP_LAG
    ):
        return "elevated"
    return "normal"


def current_pressure() -> Pressure:
    """Cached host pressure sample (refreshed every few seconds)."""
    global _cached_at, _cached_pressure
    now = time.monotonic()  # real clock: cache freshness
    if _cached_at and now - _cached_at < _CACHE_SECONDS:
        return _cached_pressure
    _cached_pressure = classify(
        load_ratio=_cpu_load_ratio(),
        avail_mem_ratio=_avail_mem_ratio(),
        loop_lag=_active_loop_lag(now),
    )
    _cached_at = now
    return _cached_pressure


def background_slots(
    active_tasks: int,
    *,
    pressure: Pressure = "normal",
    reserved_interactive: int = RESERVED_INTERACTIVE,
) -> int:
    """How many concurrent background tasks may run, leaving interactive chat slots reserved."""
    if active_tasks <= 1:
        return 1
    base = max(1, active_tasks - reserved_interactive)
    if pressure == "high":
        return 1
    if pressure == "elevated":
        return max(1, base // 2)
    return base


def background_held(
    running_total: int,
    running_background: int,
    active_tasks: int,
    *,
    pressure: Pressure | None = None,
) -> bool:
    """Whether a background task should wait so interactive work and the host stay smooth."""
    level = current_pressure() if pressure is None else pressure
    if level == "high" and active_tasks > 1 and running_total > running_background:
        return True
    return running_background >= background_slots(active_tasks, pressure=level)


def human_wake_burst_allowed(
    running_total: int,
    running_human: int,
    active_tasks: int,
    *,
    burst: int | None = None,
) -> bool:
    """Whether a ready human-priority wake may claim the bounded +1 burst slot when all normal
    slots are held by background work and no human-priority task is running yet."""
    limit = HUMAN_WAKE_BURST if burst is None else burst
    if not HUMAN_WAKE_PRIORITY_ENABLED or limit <= 0 or active_tasks <= 1:
        return False
    return running_human == 0 and running_total < active_tasks + limit
