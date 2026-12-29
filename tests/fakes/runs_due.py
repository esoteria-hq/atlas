"""Waiting, before a test scripts the fake model's next reply, for every run already due to call
it: a run woken late (a card's chat carrying on, a request owed its Subagents' reports, a
background command's news, a round still writing its note, the Wake-up of an app's change still
being read or admitted, a new connection's first review among them) would otherwise take the
reply meant for the request the test makes next (`FakeOpenAI.settle`)."""

import asyncio
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from atlas.api import (
    background_loops,
    command_notices,
    engine_work,
    task_recovery,
)
from atlas.store import (
    background_commands,
    connections,
    observations,
    resumes,
    routine_recovery,
    subagent_reports,
    task_progress,
    tasks,
    waits,
)
from atlas.store.db import connect
from atlas.store.proactive_lifecycles import WAKE_UPS
from tests.fakes.holds import PREPARING, held
from tests.waits import HANG_GUARD

_PASSES_TO_START = 3

_BRINGING = ("source_production", "source_admission")
_PASSES_TO_BRING = 2


class _Engine:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.loops = 0
        self._starting = 0
        self.ended = 0
        self.now = 0.0
        self.owner: str | None = None
        self.looks_ended = 0
        self.reads_started: Counter[str] = Counter()
        self.reads_ended: Counter[str] = Counter()
        self.brought: Counter[str] = Counter()
        self.bringing = 0
        self._wakes: list[Any] = []
        self._want_target = 0
        self._changed = threading.Condition()
        take_up, run_passes, look, read, heartbeat, prepare = (
            task_recovery.TaskRecovery.take_up_ready,
            engine_work.run_passes,
            command_notices.CommandFollower.look,
            command_notices.CommandFollower.read,
            tasks.heartbeat,
            task_recovery._prepare_monitor,  # pyright: ignore[reportPrivateUsage] - the one step that prepares a task
        )

        async def counted(recovery: task_recovery.TaskRecovery, now: float) -> None:
            try:
                await take_up(recovery, now)
            finally:
                with self._changed:
                    self.ended += 1
                    self.now = now
                    if self.ended < self._want_target:
                        for wake in list(self._wakes):
                            wake.force_pass()
                    self._changed.notify_all()

        async def looping(*args: Any, **kwargs: Any) -> None:
            wake = args[2] if len(args) > 2 else kwargs.get("wake")
            with self._changed:
                self.loops += 1
                if wake is not None:
                    self._wakes.append(wake)
                    if self.ended < self._want_target:
                        wake.force_pass()
            try:
                await run_passes(*args, **kwargs)
            finally:
                with self._changed:
                    self.loops -= 1
                    if wake is not None and wake in self._wakes:
                        self._wakes.remove(wake)
                    self._changed.notify_all()

        async def looking(*args: Any, **options: Any) -> None:
            await look(*args, **options)
            with self._changed:
                self.looks_ended += 1
                self._changed.notify_all()

        async def reading(
            follower: command_notices.CommandFollower,
            followed: background_commands.Followed,
            *args: Any,
        ) -> None:
            with self._changed:
                self.reads_started[followed.task_id] += 1
            try:
                await read(follower, followed, *args)
            finally:
                with self._changed:
                    self.reads_ended[followed.task_id] += 1
                    self._changed.notify_all()

        def renewed(database: sqlite3.Connection, owner: str, **options: Any) -> None:
            self.owner = owner
            heartbeat(database, owner, **options)

        async def preparing(*args: Any) -> None:
            # Each preparation is an asyncio task of its own, so this names its session alone.
            task: tasks.Task = args[5]
            PREPARING.set(task.session_id)
            await prepare(*args)

        monkeypatch.setattr(task_recovery.TaskRecovery, "take_up_ready", counted)
        monkeypatch.setattr(tasks, "heartbeat", renewed)
        monkeypatch.setattr(engine_work, "run_passes", looping)
        monkeypatch.setattr(command_notices.CommandFollower, "look", looking)
        monkeypatch.setattr(command_notices.CommandFollower, "read", reading)
        monkeypatch.setattr(task_recovery, "_prepare_monitor", preparing)
        self._count_bringing(monkeypatch)
        self._count_started(monkeypatch)

    @property
    def active(self) -> bool:
        return bool(self.loops or self._starting)

    def _count_bringing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        passed = background_loops.passed

        def pass_ended() -> None:
            passed()
            loop = background_loops._current.get()  # pyright: ignore[reportPrivateUsage] - the loop whose pass this ends, by name
            if loop is not None and loop.name in _BRINGING:
                with self._changed:
                    self.brought[loop.name] += 1
                    self._changed.notify_all()

        monkeypatch.setattr(background_loops, "passed", pass_ended)

    def _count_started(self, monkeypatch: pytest.MonkeyPatch) -> None:
        start_loop = background_loops.BackgroundLoops.start

        def started(
            loops: background_loops.BackgroundLoops,
            name: str,
            run: Callable[[], Awaitable[None]],
            **options: Any,
        ) -> asyncio.Task[None]:
            is_pass = getattr(run, "__func__", None) is engine_work.EngineWork._passes  # pyright: ignore[reportPrivateUsage] - tracks supervised pass loop before first_scan ends
            is_bringing = name in _BRINGING
            task = start_loop(loops, name, run, **options)
            if not (is_pass or is_bringing):
                return task
            with self._changed:
                if is_pass:
                    self._starting += 1
                if is_bringing:
                    self.bringing += 1

            def finished(_: asyncio.Task[None]) -> None:
                with self._changed:
                    if is_pass:
                        self._starting -= 1
                    if is_bringing:
                        self.bringing -= 1
                    self._changed.notify_all()

            task.add_done_callback(finished)
            return task

        monkeypatch.setattr(background_loops.BackgroundLoops, "start", started)

    def bringing_since(self, seen: tuple[int, ...]) -> bool:
        """Whether a change seen when the loops had ended `seen` passes may still be on its way:
        both loops are going and either has ended fewer than `_PASSES_TO_BRING` since."""
        with self._changed:
            return self.bringing == len(_BRINGING) and any(
                self.brought[name] - before < _PASSES_TO_BRING
                for name, before in zip(_BRINGING, seen, strict=True)
            )

    def brought_now(self) -> tuple[int, ...]:
        with self._changed:
            return tuple(self.brought[name] for name in _BRINGING)

    def read_and_admitted(self) -> None:
        """Until a whole pass of reading the apps' changes has begun and ended since now, and then
        a whole pass of admitting what was read: a change delivered before has been read and
        admitted, or never will be. Fails after `HANG_GUARD` when either loop makes no pass."""
        with self._changed:
            for name in _BRINGING:
                start = self.brought[name]
                assert self._changed.wait_for(
                    lambda name=name, start=start: self.brought[name] >= start + _PASSES_TO_BRING,
                    HANG_GUARD,
                ), f"{name} made no pass in the hang guard"

    def passes(self, more: int) -> bool:
        """Until `more` passes have ended from now; False when no engine is making passes, or
        it stops first."""
        with self._changed:
            target = self.ended + more
            self._want_target = max(self._want_target, target)
            for wake in list(self._wakes):
                wake.force_pass()
            assert self._changed.wait_for(
                lambda: not self.active or self.ended >= target, HANG_GUARD
            ), "the engine made no pass in the hang guard"
            return self.ended >= target


class Settle:
    """What `FakeOpenAI.settle` calls, set before the test builds its engine (which binds its
    pass steps as it starts); `close` as the test ends."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.engine = _Engine(monkeypatch)
        self._database: sqlite3.Connection | None = None
        self._settled_at: tuple[int, int] | None = None

    def __call__(self) -> None:
        """With an engine making passes: two more, so every step sees what the test just did
        (a card settled, a report owed), then until no run is due to call the model but one the
        test holds. Fails after `HANG_GUARD` for a run that never ends, or an engine that can
        make no pass (a test scripting inside a transaction of its own, which stops its writes)."""
        engine = self.engine
        if not engine.active or not engine.ended:
            return
        if self._database is None:
            self._database = connect()
        database = self._database
        if self._settled_at == (engine.ended, _version(database)):
            return
        if not engine.passes(2):
            return
        reads_from = engine.reads_started.copy()
        deadline = time.monotonic() + HANG_GUARD
        seen: dict[str, int] = {}
        coming_seen: dict[str, tuple[int, ...]] = {}
        busy = engine.ended
        while True:
            at = (engine.ended, _version(database))
            running, queued = _due(database, engine, read_since=reads_from)
            if running:
                busy = engine.ended
                coming_seen.clear()
            queued = [
                task
                for task_id, task in queued
                if engine.ended - max(seen.setdefault(task_id, engine.ended), busy)
                < _PASSES_TO_START
            ]
            coming = [
                change
                for key, change in _coming(database)
                if engine.bringing_since(coming_seen.setdefault(key, engine.brought_now()))
            ]
            if not running and not queued and not coming:
                self._settled_at = at
                return
            assert time.monotonic() < deadline, (
                f"a run due to call the model never ended: {running + queued + coming}"
            )
            if not engine.passes(1):
                return

    def read_and_admitted(self) -> None:
        """Until what an app delivered before now has been read and admitted (`_Engine`'s)."""
        self.engine.read_and_admitted()

    def close(self) -> None:
        if self._database is not None:
            self._database.close()


def _version(database: sqlite3.Connection) -> int:
    """Changes when another connection commits a write (SQLite's `data_version`)."""
    return int(database.execute("PRAGMA data_version").fetchone()[0])


_WOKEN: dict[str, Callable[[sqlite3.Connection, float], list[str]]] = {
    "children": lambda database, _: subagent_reports.parents_to_wake(database),
    "command": lambda database, _: tasks.polling_commands(database),
    background_commands.WAIT: lambda database, _: background_commands.with_news(database),
    "provider": lambda database, now: task_progress.retries_due(database, now=now),
    "routine-retry": routine_recovery.retries_due,
    resumes.LOST_PLACE: resumes.due,
}
assert _WOKEN.keys() >= waits.ON_ITS_WAY | waits.RESUMING, (
    "a wait the engine ends by itself that the settle can't tell is due"
)


def _coming(database: sqlite3.Connection) -> list[tuple[str, str]]:
    reviewed = dict(database.execute("SELECT connection_id, grants FROM source_bootstraps"))
    unreviewed = [
        (f"review {account.id} {grants}", f"first review of {account.provider}")
        for account in connections.list_connections(database)
        if account.state == "connected"
        and reviewed.get(account.id) != (grants := observations.grants_of(account))
    ]
    unadmitted = [
        (f"observation {row[0]}", f"unadmitted {row[1]}")
        for row in database.execute(
            "SELECT id, source FROM proactive_observations "
            f"WHERE stage IN {WAKE_UPS.sql('unadmitted')} AND stage<>'held' "
            "AND source NOT IN ('atlas.round','atlas.check')"
        )
    ]
    return unreviewed + unadmitted


def _due(
    database: sqlite3.Connection, engine: _Engine, *, read_since: Counter[str]
) -> tuple[list[str], list[tuple[str, str]]]:
    holding = held()
    rows = database.execute(
        "SELECT id, status, trigger, session_id, owner FROM tasks "
        "WHERE status IN ('ready','running')"
    ).fetchall()
    woken = {task_id for kind in _WOKEN.values() for task_id in kind(database, engine.now)}
    unread = {
        each.task_id
        for each in background_commands.following(database)
        if engine.reads_ended[each.task_id] <= read_since[each.task_id]
    }
    waiting = database.execute(
        "SELECT id, status, trigger, session_id, wait_reason FROM tasks WHERE status='waiting'"
    ).fetchall()
    queued = [row[:4] for row in rows if row[1] == "ready"] + [
        row[:4] for row in waiting if row[0] in woken
    ]
    running = [
        f"running {trigger}"
        for _, status, trigger, session, owner in rows
        if status == "running" and owner == engine.owner and session not in holding
    ] + [
        f"its background command unread, {trigger}"
        for task_id, _, trigger, session, reason in waiting
        if reason == background_commands.WAIT and task_id in unread and session not in holding
    ]
    return running, [
        (task_id, f"{status} {trigger}")
        for task_id, status, trigger, session in queued
        if session not in holding
    ]
