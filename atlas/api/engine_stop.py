"""Stopping the engine: every run finishes the step it is on and yields its task for the next
engine (a restart yield), so a deploy neither repeats a step nor leaves one uncertain."""

import asyncio
import socket
import sqlite3
from collections.abc import Awaitable, Callable
from typing import Any

import uvicorn

from atlas.harness.agent import Agent, Clock
from atlas.store import tasks

# How long a stopping engine waits for its runs' steps. systemd's TimeoutStopSec for `atlas serve`
# (infra/server/systemd/atlas-serve@.service) leaves room for it and the rest of shutting down.
WAIT_FOR_STEPS = 60.0
# How often the leases of the runs still going are renewed while the engine waits for them.
RENEW_EVERY = 0.5


async def yield_runs(
    agent: Agent, database: sqlite3.Connection, clock: Clock, *, within: float
) -> None:
    """Ask every run to yield for the restart, and any that starts after this, then wait up to
    `within` seconds for them all to end; their leases are renewed meanwhile, so a step that
    checks it still owns its task finishes as its own. Runs still going after `within` are the
    caller's to cancel; their tasks wait for the next engine as a crash leaves them."""
    agent.yield_for_restart()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within  # real clock: the restart's time limit
    while agent.running_task_ids:
        tasks.heartbeat(
            database, agent.owner, now=clock().timestamp(), active_ids=agent.running_task_ids
        )
        left = deadline - loop.time()  # real clock: the restart's time limit
        if left <= 0:
            return
        await asyncio.sleep(min(RENEW_EVERY, left))  # noqa: TID251 - renews a lease until the event loop's deadline


class EngineServer(uvicorn.Server):
    """uvicorn's server, whose stop has the runs yield (`before_stop`) before it closes any
    connection: a step still going keeps the Mac's line and the sockets it works through."""

    def __init__(self, config: uvicorn.Config, before_stop: Callable[[], Awaitable[None]]) -> None:
        super().__init__(config)
        self._before_stop = before_stop

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        await self._before_stop()
        await super().shutdown(sockets)


def serve(app: Any, before_stop: Callable[[], Awaitable[None]], **options: Any) -> None:
    """Run the engine's API as `uvicorn.run(app, **options)` does, its runs yielding first when
    it stops (`EngineServer`)."""
    EngineServer(uvicorn.Config(app, **options), before_stop).run()
