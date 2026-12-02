"""The user's Pause and Resume of their own routine, pressed so close together that the Resume
arrives while the Pause still tells the cloud computer of the run it stopped: the routine ends as
the last press left it, on and with nothing holding its runs (formal/routines, OnMeansItRuns)."""

import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import cast

from atlas.api import routines as rpc_routines
from atlas.api.contracts.routines import RoutineActionParams
from atlas.harness.agent import Agent, Clock
from atlas.integrations.cloud_computer import Asker, CloudComputer
from atlas.store import routine_states, routines, tasks
from atlas.store.db import connect
from tests.store.work_origins import NOW, run_of, saved_routine


class _SlowComputer:
    """A cloud computer that takes its time hearing of a stopped run, until let go."""

    def __init__(self) -> None:
        self.told = asyncio.Event()
        self.go_on = asyncio.Event()

    async def revoke_task(self, asker: Asker) -> None:
        self.told.set()
        await self.go_on.wait()


class _Agent:
    def stop_descendants(self, task_id: str) -> None:
        pass


class _Accounts:
    def __init__(self, computer: _SlowComputer) -> None:
        self.computer = computer

    @property
    def clock(self) -> Clock:
        return lambda: datetime.fromtimestamp(NOW + 10, UTC)

    @property
    def cloud_computer(self) -> CloudComputer | None:
        return cast(CloudComputer, self.computer)


class _Connection:
    def __init__(self, database: sqlite3.Connection, computer: _SlowComputer) -> None:
        self._database = database
        self._accounts = _Accounts(computer)

    @property
    def database(self) -> sqlite3.Connection:
        return self._database

    @property
    def agent(self) -> Agent:
        return cast(Agent, _Agent())

    @property
    def accounts(self) -> _Accounts:
        return self._accounts


def _queued(database: sqlite3.Connection, routine: routines.Routine, occurrence: str) -> tasks.Task:
    run = run_of(database, routine)
    database.execute(
        "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)", (routine.id, run.id, NOW, occurrence)
    )
    tasks.requeue(database, run, now=NOW)
    return run


def test_a_resume_while_the_pause_still_tells_the_cloud_computer_leaves_the_routine_running() -> (
    None
):
    with closing(connect()) as database:
        routine = saved_routine(database)
        _queued(database, routine, "scheduled:1")
        computer = _SlowComputer()
        connection = _Connection(database, computer)

        async def presses() -> None:
            pausing = asyncio.create_task(
                rpc_routines.change(
                    connection, RoutineActionParams(routine_id=routine.id, enabled=False)
                )
            )
            await computer.told.wait()
            resumed = await rpc_routines.change(
                connection, RoutineActionParams(routine_id=routine.id, enabled=True)
            )
            computer.go_on.set()
            paused = await pausing
            assert resumed.accepted and paused.accepted

        asyncio.run(presses())

        shown = routines.find(database, routine.id)
        assert shown is not None and shown.enabled
        later = _queued(database, routine, "scheduled:2")
        assert routine_states.run_fence(database, later.id) is None
