"""Waiting, before a test scripts the fake model's next reply, for every run already due to call
it: a run woken late (a card's chat carrying on, a request owed its Subagents' reports, a
background command's news, a round still writing its note, the Wake-up of an app's change still
being read or admitted, a new connection's first review among them) would otherwise take the
reply meant for the request the test makes next (`FakeOpenAI.settle`)."""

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
    source_observers,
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

# Passes a task may sit ready, or due to be woken, before it counts as not going to run soon: the
# engine takes up ready work, and wakes what its waits ended for, every pass.
_PASSES_TO_START = 3

# The loops that carry an app's change to its Wake-up: reading it (a new connection's first review
# among it), then admitting what was read. A change either loop has passed over twice since the
# settle saw it, with no run going meanwhile, is waiting on something else (a held workflow, an
# app's problem), not on its way.
_BRINGING = ("source_production", "source_admission")
_PASSES_TO_BRING = 2


class _Engine:
    """The engines' pass loops going on, the passes they ended (counted by the step that ends
    each, taking up ready work) and the engine's clock at the last, the owner whose leases the
    last one renewed (the engine making passes, which owns every run it starts), and the cloud
    upkeep's reads of background commands. Each task the engine prepares names its session to
    the holds reached as it does (`PREPARING`)."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.loops = 0
        self.ended = 0
        self.now = 0.0
        self.owner: str | None = None
        self.follows_started = 0
        self.follows_ended = 0
        # The passes each loop carrying an app's change ended, and how many of them are going on.
        self.brought: Counter[str] = Counter()
        self.bringing = 0
        self._changed = threading.Condition()
        take_up, run_passes, follow, heartbeat, prepare = (
            task_recovery.TaskRecovery.take_up_ready,
            engine_work.run_passes,
            command_notices.follow,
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
                    self._changed.notify_all()

        async def looping(*args: object) -> None:
            with self._changed:
                self.loops += 1
            try:
                await run_passes(*args)  # pyright: ignore[reportArgumentType] - passed on as given
            finally:
                # Cancelled as its engine stops: a stopped engine makes no more passes.
                with self._changed:
                    self.loops -= 1
                    self._changed.notify_all()

        async def followed(*args: object) -> None:
            with self._changed:
                self.follows_started += 1
            try:
                await follow(*args)  # pyright: ignore[reportArgumentType] - passed on as given
            finally:
                with self._changed:
                    self.follows_ended += 1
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
        monkeypatch.setattr(command_notices, "follow", followed)
        monkeypatch.setattr(task_recovery, "_prepare_monitor", preparing)
        self._count_bringing(monkeypatch)

    def _count_bringing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Counts the passes of the loops that carry an app's change to its Wake-up, and whether
        both are going on (an engine started without them reads no app)."""
        passed = background_loops.passed

        def pass_ended() -> None:
            passed()
            loop = background_loops._current.get()  # pyright: ignore[reportPrivateUsage] - the loop whose pass this ends, by name
            if loop is not None and loop.name in _BRINGING:
                with self._changed:
                    self.brought[loop.name] += 1
                    self._changed.notify_all()

        def going(run: Callable[..., Awaitable[None]]) -> Callable[..., Awaitable[None]]:
            async def counted(*args: object, **options: object) -> None:
                with self._changed:
                    self.bringing += 1
                try:
                    await run(*args, **options)
                finally:
                    with self._changed:
                        self.bringing -= 1
                        self._changed.notify_all()

            return counted

        monkeypatch.setattr(background_loops, "passed", pass_ended)
        for name in ("_produce", "_admit"):
            monkeypatch.setattr(source_observers, name, going(getattr(source_observers, name)))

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
            start = self.ended
            assert self._changed.wait_for(
                lambda: not self.loops or self.ended >= start + more, HANG_GUARD
            ), "the engine made no pass in the hang guard"
            return self.ended >= start + more


class Settle:
    """What `FakeOpenAI.settle` calls, set before the test builds its engine (which binds its
    pass steps as it starts); `close` as the test ends."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.engine = _Engine(monkeypatch)
        self._database: sqlite3.Connection | None = None
        # The passes ended and the database's version when the last settle found nothing due:
        # replies scripted one after another, with no pass ended and nothing written between,
        # settle once.
        self._settled_at: tuple[int, int] | None = None

    def __call__(self) -> None:
        """With an engine making passes: two more, so every step sees what the test just did
        (a card settled, a report owed), then until no run is due to call the model but one the
        test holds. Fails after `HANG_GUARD` for a run that never ends, or an engine that can
        make no pass (a test scripting inside a transaction of its own, which stops its writes)."""
        engine = self.engine
        if not engine.loops or not engine.ended:
            return
        if self._database is None:
            self._database = connect()
        database = self._database
        if self._settled_at == (engine.ended, _version(database)):
            return
        if not engine.passes(2):
            return
        follows_from = engine.follows_started
        deadline = time.monotonic() + HANG_GUARD
        seen: dict[str, int] = {}
        coming_seen: dict[str, tuple[int, ...]] = {}
        busy = engine.ended
        while True:
            # Read before what is due, so a write landing meanwhile settles the next reply.
            at = (engine.ended, _version(database))
            running, queued = _due(database, engine, read_since=follows_from)
            if running:
                busy = engine.ended
                coming_seen.clear()
            # A task ready, or due to be woken, that the engine let sit while nothing else ran is
            # waiting on something else (a queue's limit, a later engine), not due to call.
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


# For each wait the engine's next pass may end by itself, the tasks it wakes from it by the
# engine's clock: work going on by itself (`waits.ON_ITS_WAY`, and a background command's), and
# work resuming on a timer (`waits.RESUMING`, a routine's quiet retry, work that lost its place).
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
    """App changes on their way to a Wake-up, by key, as `<what> <where>`: a connection not yet
    reviewed under its grants (its first review is a Wake-up), and an observation read but not yet
    admitted (a round's and a Next check's start otherwise, `observations.pending`)."""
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
    database: sqlite3.Connection, engine: _Engine, *, read_since: int
) -> tuple[list[str], list[tuple[str, str]]]:
    """The runs going on that the engine runs, as `running <trigger>` (with the tasks whose
    background command the cloud upkeep hasn't read since the settle began: it may have ended),
    and the tasks queued to start, by id, as `<status> <trigger>`: ready, or woken on the
    engine's next pass. A run, or a task being prepared, waiting at a hold is the test's to go on
    with, and so is its session's queued work; a hold reached outside both holds no task."""
    holding = held()
    rows = database.execute(
        "SELECT id, status, trigger, session_id, owner FROM tasks "
        "WHERE status IN ('ready','running')"
    ).fetchall()
    woken = {task_id for kind in _WOKEN.values() for task_id in kind(database, engine.now)}
    unread: set[str] = (
        {each.task_id for each in background_commands.following(database)}
        if engine.follows_ended <= read_since
        else set()
    )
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
