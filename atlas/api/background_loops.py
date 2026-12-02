"""The engine's long-lived background loops, each run under supervision: one that fails, or ends
when it should go on (returning, or cancelled by anything but the engine stopping it), is logged
and started again after a wait that doubles while it keeps failing; each says when it finishes a
pass (`passed`), and one that hasn't for `STALLS_AFTER` reads stalled. `/health` reports every
loop, and is not ok while one is restarting or stalled
(docs/adr/2026-10-26-background-work-keeps-going-or-says-it-stopped.md). Forget everything
stops them all while it runs (`paused`): each loop's run going is cancelled where it waits, so
nothing it read before is kept after, and none starts again until it has finished
(docs/adr/2026-11-09-forget-everything-holds-new-work.md); the one-off tasks it stops
(`one_offs`, `atlas.one_off_tasks`) stop with them."""

import asyncio
import contextvars
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from atlas.api.contracts.health import LoopFailure, LoopHealth, LoopState
from atlas.one_off_tasks import OneOffTasks

logger = logging.getLogger(__name__)

# Seconds a failed loop waits before it starts again the first time; each failure in a row doubles
# it, up to `LONGEST_RESTART_WAIT`. Tests shorten it.
FIRST_RESTART_WAIT = 1.0
# The longest a loop failing again and again waits between starts, in seconds. A loop that ran this
# long before it failed is starting a new run of failures, so it waits `FIRST_RESTART_WAIT` again.
LONGEST_RESTART_WAIT = 300.0
# Seconds without a pass after which a loop reads stalled: well past the longest pass any loop
# makes, whose every call out of the engine is bounded by a timeout of its own. Tests shorten it.
STALLS_AFTER = 15 * 60.0
# Seconds `paused` waits for the loops' runs it cancelled to end, on the event loop's clock: well
# past any loop's unwinding, which only a loop that swallows its cancellation outlasts.
STOPS_WITHIN = 30.0


@dataclass
class _Loop:
    name: str
    # Whether it says when it finishes a pass; one that doesn't never reads stalled.
    passes: bool
    # Seconds without a pass before it reads stalled; None: `STALLS_AFTER`.
    stalls_after: float | None
    # Whether Forget everything's pause stops it.
    pauses: bool
    # When it last passed or started, on the monotonic clock.
    last_pass: float
    restarting: bool = False
    restarts: int = 0
    # How it last stopped when it should have gone on; None until it does.
    failure: LoopFailure | None = None
    # Its run going, while one is.
    running: asyncio.Task[None] | None = None
    # The work its passes handed to tasks of their own (`part_of_pass`), still going.
    parts: set[asyncio.Task[Any]] = field(default_factory=set[asyncio.Task[Any]])


_current: contextvars.ContextVar[_Loop | None] = contextvars.ContextVar(
    "background_loop", default=None
)


class NotStopped(RuntimeError):
    """A loop's run went on after it was cancelled (`paused`)."""


def part_of_pass(task: asyncio.Task[Any]) -> None:
    """`task` is part of the pass of the loop running this (preparing work it took up, say), so
    `paused` stops it with the loop's run (no-op outside a supervised loop)."""
    loop = _current.get()
    if loop is not None:
        loop.parts.add(task)
        task.add_done_callback(loop.parts.discard)


def passed() -> None:
    """The loop running this finished a pass (no-op outside a supervised loop)."""
    loop = _current.get()
    if loop is not None:
        # real clock: when a loop last passed, which its health reads
        loop.last_pass = time.monotonic()


class BackgroundLoops:
    """The engine's background loops, by name, each started under supervision, and its one-off
    background tasks (`one_offs`)."""

    def __init__(self) -> None:
        self._loops: dict[str, _Loop] = {}
        self.one_offs = OneOffTasks()
        # Clear while `paused`: no loop's run starts.
        self._going = asyncio.Event()
        self._going.set()

    def start(
        self,
        name: str,
        run: Callable[[], Awaitable[None]],
        *,
        stalls_after: float | None = None,
        passes: bool = True,
        pauses: bool = True,
    ) -> asyncio.Task[None]:
        """Run `run()` on the running event loop for as long as the engine runs: started again
        after a wait whenever it raises or returns. Cancelling the task stops it for good and
        takes it off health. `stalls_after` (default `STALLS_AFTER`) applies to a loop that
        `passes`; one that doesn't (it only waits on loops of its own) never reads stalled. One
        that doesn't `pause` goes on through Forget everything: it must read none of the user's
        data (the outbound watchdog, which tells systemd the engine is alive)."""
        # real clock: when a loop last passed, which its health reads
        loop = _Loop(name, passes, stalls_after, pauses, time.monotonic())
        self._loops[name] = loop
        return asyncio.get_running_loop().create_task(self._supervise(loop, run))

    @asynccontextmanager
    async def paused(self) -> AsyncGenerator[None]:
        """Every loop stopped until this ends: its run going cancelled, waited out, and no run of
        any loop, one started meanwhile included, begun until then; each then starts again as
        after a restart, with no wait and no failure counted. The work a pass handed to tasks of its
        own (`part_of_pass`) is cancelled with it, and so is each one-off task Forget everything
        stops (`OneOffTasks.hold`), one started meanwhile included; a card's action writing the
        user's data (`OneOffTasks.writing`) has that write waited for, not cancelled, and not the
        rest of its task. A loop must already
        survive being cancelled at any wait, as the engine stops it that way; one whose run still
        goes on, or a card's action still writing, `STOPS_WITHIN` seconds later raises
        `NotStopped`, the loops going again, before anything ran under the pause."""
        self._going.clear()
        try:
            await self._stop_runs(self.one_offs.hold())
            yield
        finally:
            self._going.set()
            self.one_offs.go_on()

    async def _stop_runs(self, one_offs: list[asyncio.Future[Any]]) -> None:
        loops = [loop for loop in self._loops.values() if loop.pauses]
        going: list[asyncio.Future[Any]] = [
            task
            for loop in loops
            for task in (loop.running, *loop.parts)
            if task is not None and not task.done()
        ]
        for task in going:
            task.cancel()
        going += one_offs
        if not going:
            return
        _, stuck = await asyncio.wait(going, timeout=STOPS_WITHIN)
        if stuck:
            names = sorted(loop.name for loop in loops if loop.running in stuck)
            names += self.one_offs.kinds(list(stuck))
            logger.error("loops still running %ss after they were stopped: %s", STOPS_WITHIN, names)
            raise NotStopped(f"the {', '.join(names) or 'background'} work didn't stop")

    def health(self) -> list[LoopHealth]:
        now = time.monotonic()  # real clock: a loop's health: how long since it passed
        return [
            LoopHealth(
                name=loop.name,
                state=_state(loop, now),
                restarts=loop.restarts,
                failure=loop.failure,
            )
            for loop in self._loops.values()
        ]

    async def _supervise(self, loop: _Loop, run: Callable[[], Awaitable[None]]) -> None:
        # Tasks the loop starts inherit it; a loop of their own, supervised, sets its own.
        _current.set(loop)
        streak = 0
        try:
            while True:
                # Woken by one pause's end, a second may have begun before this ran.
                while loop.pauses and not self._going.is_set():
                    await self._going.wait()
                # real clock: how long a run lasted, which its restart backoff reads
                started = time.monotonic()
                loop.restarting, loop.last_pass = False, started
                # A task of its own, so `paused` can cancel the run without stopping the loop.
                loop.running = asyncio.create_task(_awaited(run))
                try:
                    await loop.running
                    loop.failure = LoopFailure(how="returned")
                    logger.error("the %s loop ended; starting it again", loop.name)
                except asyncio.CancelledError:
                    if _being_cancelled():
                        raise  # the engine is stopping it
                    if loop.pauses and not self._going.is_set():
                        continue  # paused: it starts again once the pause ends
                    loop.failure = LoopFailure(how="cancelled")
                    logger.exception("the %s loop was cancelled; starting it again", loop.name)
                except Exception as error:
                    loop.failure = LoopFailure(how="raised", error=type(error).__name__)
                    logger.exception("the %s loop failed; starting it again", loop.name)
                # real clock: how long a run lasted, which its restart backoff reads
                streak = 1 if time.monotonic() - started >= LONGEST_RESTART_WAIT else streak + 1
                loop.restarting = True
                wait = FIRST_RESTART_WAIT * 2 ** (streak - 1)
                await asyncio.sleep(min(wait, LONGEST_RESTART_WAIT))  # noqa: TID251 - a retry's backoff after a failure
                loop.restarts += 1
        finally:
            if self._loops.get(loop.name) is loop:
                del self._loops[loop.name]


async def _awaited(run: Callable[[], Awaitable[None]]) -> None:
    await run()


def _being_cancelled() -> bool:
    """Whether someone cancelled the running task (stopping it), rather than a CancelledError
    rising from something it awaited."""
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


def _state(loop: _Loop, now: float) -> LoopState:
    if loop.restarting:
        return "restarting"
    stalls_after = STALLS_AFTER if loop.stalls_after is None else loop.stalls_after
    return "stalled" if loop.passes and now - loop.last_pass > stalls_after else "running"
