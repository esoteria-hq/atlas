"""Stop and revoke durable tasks when a standing routine pauses, stops, or ends."""

import sqlite3
from collections.abc import Collection
from contextlib import suppress
from typing import Protocol

from atlas.harness.agent import Agent, Clock
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.store import routines, tasks
from atlas.store.db import transaction


class _StopAccounts(Protocol):
    @property
    def clock(self) -> Clock: ...
    @property
    def cloud_computer(self) -> CloudComputer | None: ...


class _StopConnection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def agent(self) -> Agent: ...
    @property
    def accounts(self) -> _StopAccounts: ...


async def stop_runs(
    connection: _StopConnection,
    routine_id: str,
    *,
    unstarted_only: bool = False,
    cancel_derived: bool = True,
    keeping: Collection[str] = (),
) -> None:
    """Stop active runs for `routine_id` and revoke their cloud tasks."""
    stopped = stopped_runs(
        connection,
        routine_id,
        unstarted_only=unstarted_only,
        cancel_derived=cancel_derived,
        keeping=keeping,
    )
    await revoked(connection, stopped)


def stopped_runs(
    connection: _StopConnection,
    routine_id: str,
    *,
    unstarted_only: bool,
    cancel_derived: bool,
    keeping: Collection[str],
) -> list[tasks.Task]:
    """Commit task stops for unfinished runs of `routine_id`, skipping `keeping`."""
    now = connection.accounts.clock().timestamp()
    stopped: list[tasks.Task] = []
    with transaction(connection.database):
        for task in routines.unfinished(connection.database, routine_id):
            if task.id in keeping:
                continue
            if unstarted_only and (task.status == "running" or task.iterations > 0):
                continue
            if (
                unstarted_only
                and connection.database.execute(
                    "SELECT 1 FROM proactive_observations WHERE task_id=?", (task.id,)
                ).fetchone()
            ):
                continue
            ids = tasks.stop(connection.database, task.id, now=now, cancel_routines=cancel_derived)
            connection.agent.stop_descendants(task.id)
            stopped.extend(
                found for task_id in ids if (found := tasks.find(connection.database, task_id))
            )
    return stopped


async def revoked(connection: _StopConnection, stopped: list[tasks.Task]) -> None:
    """Revoke cloud-computer leases for already stopped `tasks`."""
    computer = connection.accounts.cloud_computer
    if computer is not None:
        for task in stopped:
            with suppress(CloudComputerError):
                await computer.revoke_task(
                    Asker(task.session_id, task.trigger, task.id, task.epoch)
                )


async def interrupt_tasks(connection: _StopConnection, ids: list[str]) -> None:
    """Interrupt local descendants and revoke cloud-computer leases for task `ids`."""
    for identity in ids:
        connection.agent.stop_descendants(identity)
        task = tasks.find(connection.database, identity)
        if task and (computer := connection.accounts.cloud_computer):
            with suppress(CloudComputerError):
                await computer.revoke_task(
                    Asker(task.session_id, task.trigger, task.id, task.epoch)
                )
