"""The computer Atlas runs on waking from sleep, and Atlas catching up on what fell due meanwhile.
While the computer sleeps nothing runs. Each pass reads the kernel's own count of time asleep
(`kernel_gauge`): the gap between a clock that counts sleep and one that doesn't, so a screen
unlocked, a network lost or the wall clock set never reads as a sleep. When the count grew by
`LEAST_SLEEP` or more, the pass keeps the sleep, the routines whose runs fell due, the Round slot
current and every source reader, woken to read on from its cursor as at engine start
(`source_catch_up`). It runs before the scheduler's step, so the routines are counted before the
scheduler takes them up; the scheduler and the Round then catch up by their own rules (one run per
routine, or a missed-run card past its catch-up window; the current Round slot only), and What
Atlas did tells where it stands (`store.trail_sleeps`). The count read is kept with the sleep, so
a restart finds no second sleep, and one kept as Atlas stopped finds a sleep across the restart.
Hosted engines have no local sleep gauge."""

import json
import logging
import sqlite3
import sys
import time
from collections.abc import Callable

from atlas import paths
from atlas.api import rounds as round_slots
from atlas.api import source_catch_up
from atlas.proactive import scheduler
from atlas.proactive.schedules import starts_at
from atlas.store import computer_sleeps, routines, source_wakes
from atlas.store.computer_sleeps import Gauge, Noticed
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# The least growth in the count taken as a sleep: less is the two clocks' own drift.
LEAST_SLEEP = 1.0
# How far two readings of when this boot began may differ and still be one boot: the reading
# leans on the wall clock, which moves when it is set or synced.
SAME_BOOT_WITHIN = 600.0

# The kernel's count of seconds asleep since boot, and when the boot began, given the wall clock's
# `now`; None where the kernel can't say.
type SleepGauge = Callable[[float], Gauge | None]


def local_sleep_gauge() -> SleepGauge | None:
    """Follow the engine host's power only for a profile created by local setup."""
    if sys.platform not in {"darwin", "linux"}:
        return None
    try:
        connection: object = json.loads(paths.client_file().read_text())
    except (OSError, ValueError):
        return None
    match connection:
        case {"self_hosted": True}:
            return kernel_gauge
        case _:
            return None


def kernel_gauge(now: float) -> Gauge | None:
    """Linux counts sleep in CLOCK_BOOTTIME and not in CLOCK_MONOTONIC; macOS counts it in
    CLOCK_MONOTONIC_RAW and not in CLOCK_UPTIME_RAW. Elsewhere, None."""
    if sys.platform == "linux":
        counted = time.clock_gettime(time.CLOCK_BOOTTIME)
        awake = time.clock_gettime(time.CLOCK_MONOTONIC)
    elif sys.platform == "darwin":
        counted = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        awake = time.clock_gettime(time.CLOCK_UPTIME_RAW)
    else:
        return None
    return Gauge(boot_at=now - counted, asleep=max(0.0, counted - awake))


class WakeCatchUp:
    """A step of each pass, before the scheduler's: keeps each sleep and sets its catch-up going.
    `rounds` says whether this engine runs the Round."""

    def __init__(
        self, database: sqlite3.Connection, gauge: SleepGauge = kernel_gauge, *, rounds: bool
    ) -> None:
        self._database, self._gauge, self._rounds = database, gauge, rounds
        self._last: Gauge | None = None

    def tick(self, now: float) -> None:
        reading = self._gauge(now)
        if reading is None:
            return
        before = self._last or computer_sleeps.gauge(self._database)
        if before is None or not _one_boot(before, reading):
            computer_sleeps.keep_gauge(self._database, reading)
        elif reading.asleep - before.asleep >= LEAST_SLEEP:
            self._catch_up(before, reading, now, "running" if self._last else "starting")
        self._last = reading

    def _catch_up(self, before: Gauge, reading: Gauge, now: float, noticed: Noticed) -> None:
        slept = reading.asleep - before.asleep
        database = self._database
        # One transaction: a stop partway leaves the gauge as it was, so the next start does it all.
        with transaction(database):
            # Only runs that came due while the computer slept: one due before it (a one-off
            # waiting behind its last run) isn't the sleep's to catch up.
            due = [
                (routine.id, routine.next_at, scheduler.runs_due(routine, now))
                for routine in routines.list_routines(database)
                if routine.next_at is not None
                and scheduler.is_due(database, routine, now)
                and (starts_at(routine) or now) >= now - slept
            ]
            woken = source_catch_up.wake_all(database, now=now, after_sleep=True)
            sources = [
                (connection_id, key, source_wakes.read(database, connection_id, key))
                for connection_id, key in woken
            ]
            computer_sleeps.record(
                database,
                slept_seconds=slept,
                woke_at=now,
                noticed=noticed,
                round_slot_at=round_slots.slot_at(now) if self._rounds else None,
                routines=due,
                sources=sources,
                reading=reading,
            )
        logger.info(
            "The computer slept %d min; catching up %d routines and %d source readers",
            slept // 60,
            len(due),
            len(sources),
        )


def _one_boot(earlier: Gauge, later: Gauge) -> bool:
    return (
        abs(later.boot_at - earlier.boot_at) <= SAME_BOOT_WITHIN
        and later.asleep >= earlier.asleep - LEAST_SLEEP
    )
