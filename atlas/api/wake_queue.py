"""One event-driven wake-up queue for the engine's background loops.

Wakes waiting loops immediately when a database write commits, when a test moves its clock, or
when an explicit signal arrives, and sleeps quietly until the next scheduled deadline or a slow
external-process check instead of polling SQLite every half second."""

import asyncio
import contextlib
import sqlite3
import threading
from collections.abc import Callable
from typing import Protocol, runtime_checkable
from weakref import WeakKeyDictionary

from atlas import paths
from atlas.harness.agent import Clock
from atlas.store import db, tasks

# Seconds between `PRAGMA data_version` checks for commits from external processes (`atlas worker`)
# while the engine is idle.
EXTERNAL_CHECK_EVERY = 5.0
# Seconds between safety sweeps when completely idle (catches manual filesystem/config changes).
IDLE_SWEEP_EVERY = 60.0
# Heartbeat cadence for idle loops that sleep on `WakeQueue`, well under `STALLS_AFTER` (15 min).
IDLE_HEARTBEAT_EVERY = 60.0
# Short coalesce window so multi-commit bursts and in-flight tool steps settle into one pass
# (5x faster than the previous 500 ms polling, while preventing zero-millisecond wake races).
COALESCE_SECONDS = 0.1

type WakeSnapshot = tuple[int, int]

_MODEL_PROBLEM_AT = (
    "CASE WHEN resets_at IS NOT NULL THEN resets_at ELSE COALESCE(tried_at, since) + 60.0 END"
)
_NEXT_DEADLINE_SQL = f"""
SELECT MIN(at) FROM (
    SELECT MIN(next_at) AS at FROM task_retries WHERE next_at > :now
    UNION ALL
    SELECT MIN(next_at) FROM routine_retries WHERE next_at > :now
    UNION ALL
    SELECT MIN(next_at) FROM task_resumes WHERE next_at > :now
    UNION ALL
    SELECT MIN(until_at) FROM execution_attention
        WHERE declined = 0 AND until_at IS NOT NULL AND until_at > :now
    UNION ALL
    SELECT MIN(until_at) FROM approval_attention WHERE until_at IS NOT NULL AND until_at > :now
    UNION ALL
    SELECT MIN(retry_at) FROM failed_yeses
        WHERE retry = 'due' AND retry_at IS NOT NULL AND retry_at > :now
    UNION ALL
    SELECT MIN(deliver_at) FROM execution_cards
        WHERE visible = 0 AND deliver_at IS NOT NULL AND delivery_paused = 0 AND deliver_at > :now
    UNION ALL
    SELECT MIN(next_at) FROM routines
        WHERE enabled = 1 AND deleted = 0 AND next_at IS NOT NULL AND next_at > :now
    UNION ALL
    SELECT MIN(ends_at) FROM routines
        WHERE deleted = 0 AND ends_at IS NOT NULL AND ends_at > :now
    UNION ALL
    SELECT MIN(check_at) FROM open_items
        WHERE status = 'open' AND check_at IS NOT NULL AND check_at > :now
    UNION ALL
    SELECT MIN(check_ends_at) FROM open_items
        WHERE status = 'open' AND check_ends_at IS NOT NULL AND check_ends_at > :now
    UNION ALL
    SELECT MIN(lease_until) FROM task_notifications
        WHERE delivered = 0 AND lease_until IS NOT NULL AND lease_until > :now
    UNION ALL
    SELECT MIN(lease_until) FROM tasks
        WHERE status = 'running' AND lease_until IS NOT NULL AND lease_until > :now
    UNION ALL
    SELECT MIN(updated_at + 86400.0) FROM tasks
        WHERE status = 'waiting' AND wait_reason = 'checkpoint' AND updated_at + 86400.0 > :now
    UNION ALL
    SELECT MIN({_MODEL_PROBLEM_AT}) FROM model_problem WHERE ({_MODEL_PROBLEM_AT}) > :now
    UNION ALL
    SELECT MIN(started_at + 86400.0) FROM guest_week
        WHERE paid_at IS NULL AND started_at + 86400.0 > :now
    UNION ALL
    SELECT MIN(reported_at + 300.0) FROM coordinator_reports
        WHERE decision IS NULL AND reported_at + 300.0 > :now
) WHERE at IS NOT NULL
"""

_queues_lock = threading.Lock()
_queues_by_db: dict[int, "WakeQueue"] = {}


@runtime_checkable
class _SubscribableClock(Protocol):
    def subscribe(self, on_move: Callable[[], None]) -> Callable[[], None]: ...


def for_database(database: sqlite3.Connection) -> "WakeQueue | None":
    """Return the bound `WakeQueue` for `database`, if an engine owns it."""
    with _queues_lock:
        return _queues_by_db.get(id(database))


def signal_all() -> None:
    """Signal every bound `WakeQueue` (used by test helpers waiting for background passes)."""
    with _queues_lock:
        queues = list(_queues_by_db.values())
    for queue in queues:
        queue.signal()


def _config_mtime() -> int:
    try:
        return paths.config_file().stat().st_mtime_ns
    except OSError:
        return 0


def _credentials_mtime() -> int:
    try:
        return paths.credentials_dir().stat().st_mtime_ns
    except OSError:
        return 0


class WakeQueue:
    """Shared wake-up hub bound to the engine's event loop, database, and clock."""

    def __init__(self, database: sqlite3.Connection | None, clock: Clock) -> None:
        self._database = database
        self._clock = clock
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._version = 0
        self._forced = 0
        self._own_writes: WeakKeyDictionary[asyncio.Task[object], int] = WeakKeyDictionary()
        self._waiters: set[asyncio.Event] = set()
        self._pass_waiters: set[asyncio.Event] = set()
        self._force_waiters: set[asyncio.Event] = set()
        self._unsubscribes: list[Callable[[], None]] = []
        self._last_stamp: tuple[int, int] | None = None
        self._last_config_mtime: int = _config_mtime()
        self._last_credentials_mtime: int = _credentials_mtime()
        self._active_ids: Callable[[], frozenset[str]] = frozenset

    def set_active_ids(self, active_ids: Callable[[], frozenset[str]]) -> None:
        """Register the callback returning currently running or preparing task ids."""
        self._active_ids = active_ids

    def next_deadline(self, now: float, *, ready_wait: float) -> float | None:
        """Earliest timestamp when a pass step needs to run without a new database write."""
        if self._database is None:
            return None
        return next_pass_deadline(
            self._database,
            now,
            active_ids=self._active_ids(),
            ready_wait=ready_wait,
        )

    @property
    def database(self) -> sqlite3.Connection | None:
        return self._database

    @property
    def version(self) -> int:
        return self._version

    @property
    def forced(self) -> int:
        return self._forced

    def _own_count(self) -> int:
        try:
            task = asyncio.current_task()
        except RuntimeError:
            return 0
        if task is None:
            return 0
        return self._own_writes.get(task, 0)

    def snapshot(self) -> WakeSnapshot:
        """Capture `(version, own_writes)` before a pass so `pace()` distinguishes this task's
        own database writes from commits by sibling coroutines, other threads, or clock moves."""
        return (self._version, self._own_count())

    def has_external_change(self, before: WakeSnapshot) -> bool:
        """Whether another task, thread, external process, or clock move signaled since `before`."""
        version_before, own_before = before
        return (self._version - version_before) > (self._own_count() - own_before)

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        """Subscribe to in-process database commits and movable test clocks on `loop`."""
        self.close()
        self._loop = loop
        self._last_config_mtime = _config_mtime()
        self._last_credentials_mtime = _credentials_mtime()
        if self._database is not None:
            self._last_stamp = db.change_stamp(self._database)
            self._unsubscribes.append(db.subscribe(self._database, self.signal))
            with _queues_lock:
                _queues_by_db[id(self._database)] = self
        if isinstance(self._clock, _SubscribableClock):
            self._unsubscribes.append(self._clock.subscribe(self.signal_external))

    def close(self) -> None:
        """Unsubscribe from the database and clock and release waiting tasks."""
        if self._database is not None:
            with _queues_lock:
                if _queues_by_db.get(id(self._database)) is self:
                    del _queues_by_db[id(self._database)]
        for unsubscribe in self._unsubscribes:
            unsubscribe()
        self._unsubscribes.clear()
        self._loop = None
        for event in list(self._waiters):
            event.set()
        for event in list(self._pass_waiters):
            event.set()
        for event in list(self._force_waiters):
            event.set()

    def signal(self) -> None:
        """Wake waiting loops on a database commit; same-loop commits are attributed to the
        current task so a loop never self-wakes while still waking every sibling coroutine."""
        loop = self._loop
        if loop is None or loop.is_closed():
            with self._lock:
                self._version += 1
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            task = asyncio.current_task(loop)
            if task is not None:
                self._own_writes[task] = self._own_writes.get(task, 0) + 1
            self._bump()
            return
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(self._bump)

    def signal_external(self) -> None:
        """Wake every waiting loop without attributing the signal to any coroutine (used for
        clock moves and external-process commits)."""
        loop = self._loop
        if loop is None or loop.is_closed():
            with self._lock:
                self._version += 1
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._bump()
            return
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(self._bump)

    def force_pass(self) -> None:
        """Ask only the pass loop for an immediate full pass (used by test settlement helpers),
        without waking unrelated loops such as brief delivery."""
        with self._lock:
            self._forced += 1
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._wake_passes()
            return
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(self._wake_passes)

    def _wake_passes(self) -> None:
        for event in list(self._pass_waiters):
            event.set()
        for event in list(self._force_waiters):
            event.set()

    def _bump(self) -> None:
        with self._lock:
            self._version += 1
        for event in list(self._waiters):
            event.set()
        for event in list(self._pass_waiters):
            event.set()

    def poll_external(self) -> bool:
        """Check whether an external process committed to SQLite, `config.yaml` changed, or a
        credential/binding file was added or removed; if so, wake waiting loops and return True."""
        db_changed = False
        if self._database is not None:
            stamp = db.change_stamp(self._database)
            if stamp != self._last_stamp:
                self._last_stamp = stamp
                db_changed = True
        mtime = _config_mtime()
        config_changed = mtime != self._last_config_mtime
        if config_changed:
            self._last_config_mtime = mtime
        cred_mtime = _credentials_mtime()
        cred_changed = cred_mtime != self._last_credentials_mtime
        if cred_changed:
            self._last_credentials_mtime = cred_mtime
        if db_changed or cred_changed:
            self._bump()
        elif config_changed:
            self._wake_passes()
        return db_changed or config_changed or cred_changed

    def record_settled(self) -> None:
        """Snapshot the database stamp and config/credentials mtimes after a pass settles."""
        self._last_config_mtime = _config_mtime()
        self._last_credentials_mtime = _credentials_mtime()
        if self._database is not None:
            self._last_stamp = db.change_stamp(self._database)

    async def coalesce_pass(self, forced: int, max_wait: float) -> None:
        """Coalesce rapid non-forced wake signals; only `force_pass()` cuts the wait short."""
        delay = min(COALESCE_SECONDS, max_wait)
        if delay <= 0 or self._forced != forced:
            return
        event = asyncio.Event()
        self._force_waiters.add(event)
        try:
            if self._forced != forced:
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(event.wait(), timeout=delay)
        finally:
            self._force_waiters.discard(event)

    async def wait_for_pass(
        self, since: int, forced: int, *, seconds: float, coalesce: float = COALESCE_SECONDS
    ) -> bool:
        """Sleep until `version` or `forced` advances, or `seconds` elapse."""
        if self._forced != forced:
            await asyncio.sleep(0)  # noqa: TID251 - yield event loop so a woken loop never starves siblings
            return True
        if self._version != since:
            await self.coalesce_pass(forced, coalesce)
            return True
        if seconds <= 0:
            await asyncio.sleep(0)  # noqa: TID251 - yield event loop on zero wait
            return False
        event = asyncio.Event()
        self._pass_waiters.add(event)
        try:
            if self._forced != forced:
                await asyncio.sleep(0)  # noqa: TID251 - yield event loop so a woken loop never starves siblings
                return True
            if self._version != since:
                await self.coalesce_pass(forced, coalesce)
                return True
            try:
                await asyncio.wait_for(event.wait(), timeout=seconds)
            except TimeoutError:
                return self._version != since or self._forced != forced
            else:
                if self._forced == forced:
                    await self.coalesce_pass(forced, coalesce)
                return True
        finally:
            self._pass_waiters.discard(event)

    async def wait(self, since: int, *, seconds: float, coalesce: float = COALESCE_SECONDS) -> bool:
        """Sleep until `version` advances past `since` or `seconds` elapse.
        Returns True when woken by a signal, False on timeout."""
        delay = min(coalesce, max(0.0, seconds))
        if self._version != since:
            await asyncio.sleep(delay)  # noqa: TID251 - coalesce rapid wake signals
            return True
        if seconds <= 0:
            await asyncio.sleep(0)  # noqa: TID251 - yield event loop on zero wait
            return False
        event = asyncio.Event()
        self._waiters.add(event)
        try:
            if self._version != since:
                await asyncio.sleep(delay)  # noqa: TID251 - coalesce rapid wake signals
                return True
            try:
                await asyncio.wait_for(event.wait(), timeout=seconds)
            except TimeoutError:
                return self._version != since
            else:
                await asyncio.sleep(delay)  # noqa: TID251 - coalesce rapid wake signals
                return True
        finally:
            self._waiters.discard(event)

    async def sleep_until_change(
        self,
        since: int,
        *,
        seconds: float,
        on_tick: Callable[[], None] | None = None,
        coalesce: float = COALESCE_SECONDS,
    ) -> bool:
        """Sleep until `signal()` fires or `seconds` elapse, calling `on_tick()` at least
        every `IDLE_HEARTBEAT_EVERY` seconds so loop health stays running."""
        remaining = seconds
        while remaining > 0:
            step = min(remaining, IDLE_HEARTBEAT_EVERY)
            if await self.wait(since, seconds=step, coalesce=coalesce):
                return True
            if on_tick is not None:
                on_tick()
            remaining -= step
        return self._version != since

    async def pace(
        self,
        before: WakeSnapshot,
        *,
        seconds: float,
        on_tick: Callable[[], None] | None = None,
        coalesce: float = COALESCE_SECONDS,
    ) -> bool:
        """Yield if another coroutine, thread, or clock move signaled during the pass; otherwise
        sleep until the next signal or `seconds` elapse (never self-waking on this task's own
        writes)."""
        if self.has_external_change(before):
            await asyncio.sleep(min(coalesce, max(0.0, seconds)))  # noqa: TID251 - coalesce rapid wake signals
            return True
        return await self.sleep_until_change(
            self._version, seconds=seconds, on_tick=on_tick, coalesce=coalesce
        )


def next_pass_deadline(
    database: sqlite3.Connection,
    now: float,
    *,
    active_ids: frozenset[str],
    ready_wait: float,
) -> float | None:
    """Earliest epoch timestamp when any pass step needs to run without a new database write."""
    candidates: list[float] = []
    if active_ids:
        candidates.append(now + tasks.LEASE / 3)
    if (
        database.execute("SELECT 1 FROM tasks WHERE status = 'ready' LIMIT 1").fetchone()
        is not None
    ):
        return now + ready_wait
    row = database.execute(_NEXT_DEADLINE_SQL, {"now": now}).fetchone()
    if row is not None and row[0] is not None:
        candidates.append(float(row[0]))
    if (
        database.execute("SELECT 1 FROM approvals WHERE status = 'pending' LIMIT 1").fetchone()
        is not None
    ):
        candidates.append(now + 5.0)
    return min(candidates) if candidates else None
