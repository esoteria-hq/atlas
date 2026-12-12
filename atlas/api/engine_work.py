"""The engine's services and its own background work, run from one list of concerns.

See docs/adr/2026-11-09-engine-services-declare-what-they-need.md."""

import asyncio
import heapq
import inspect
import logging
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial

from atlas import host_load
from atlas.api.background_loops import BackgroundLoops, passed
from atlas.api.wake_queue import EXTERNAL_CHECK_EVERY, IDLE_SWEEP_EVERY, WakeQueue
from atlas.harness.agent import Clock

logger = logging.getLogger(__name__)

# Seconds between the pass loop's passes, when due work starts and leases are renewed.
PASS_EVERY = 0.5
_DEFAULT_PASS_EVERY = PASS_EVERY
_MAX_SETTLE_BURST = 4


@dataclass(frozen=True)
class EveryPass:
    """A step of every pass of the pass loop, given the pass's moment (epoch seconds), in the
    list's order; an awaitable it returns is awaited before the next step."""

    tick: Callable[[float], object]


@dataclass(frozen=True)
class Every:
    """A loop of its own: `run`, then `seconds()` later again; a run that raises is logged with
    `failed` and the next still comes. `stalls_after` and `pauses` are `BackgroundLoops.start`'s.
    With `wake_on_event`, an engine `WakeQueue` signal wakes the wait early."""

    seconds: Callable[[], float]
    run: Callable[[], Awaitable[object]]
    failed: str
    stalls_after: float | None = None
    pauses: bool = True
    wake_on_event: bool = False


@dataclass(frozen=True)
class Loop:
    """A long-lived coroutine of its own, supervised; `passes` and `stalls_after` are
    `BackgroundLoops.start`'s."""

    run: Callable[[], Awaitable[None]]
    passes: bool = True
    stalls_after: float | None = None


@dataclass(frozen=True)
class Passes:
    """Where the pass loop starts among the loops; it runs every `EveryPass` concern."""


PASSES = Passes()

type Cadence = EveryPass | Every | Loop | Passes


@dataclass(frozen=True)
class Concern:
    """One of the engine's services or one piece of its own work. `needs` names the concerns it
    uses, which start before it and close after it. `start` runs once as the engine starts, before
    any loop; `close` once as it stops, after its loop ended. Either may be async."""

    name: str
    cadence: Cadence | None = None
    start: Callable[[], object] | None = None
    close: Callable[[], object] | None = None
    needs: tuple[str, ...] = ()


class EngineWork:
    """The engine's concerns, started and stopped together, each after what it needs."""

    def __init__(
        self,
        loops: BackgroundLoops,
        concerns: Sequence[Concern],
        clock: Clock,
        *,
        wake: WakeQueue | None = None,
    ) -> None:
        twice = [name for name, count in Counter(c.name for c in concerns).items() if count > 1]
        if twice:
            raise ValueError(f"concerns registered twice: {', '.join(twice)}")
        passes = [c.name for c in concerns if isinstance(c.cadence, Passes)]
        steps = [(c.name, c.cadence) for c in concerns if isinstance(c.cadence, EveryPass)]
        if len(passes) > 1 or (steps and not passes):
            raise ValueError("every-pass concerns need exactly one pass loop (PASSES)")
        self._loops, self._concerns, self._clock = loops, start_order(concerns), clock
        self._wake = wake
        self._steps = steps
        self._pass_loop = passes[0] if passes else None
        self._running: dict[str, asyncio.Task[None]] = {}
        self._closed: set[str] = set()
        self.started: list[str] = []

    @property
    def wake(self) -> WakeQueue | None:
        """The shared wake-up queue driving event-driven loops, if attached."""
        return self._wake

    @property
    def names(self) -> list[str]:
        """Every concern, in the order they start."""
        return [c.name for c in self._concerns]

    @property
    def closed(self) -> list[str]:
        """The concerns closed so far, in the order they closed."""
        return [c.name for c in reversed(self._concerns) if c.name in self._closed]

    async def start(self) -> None:
        """Every concern's start, in order, then every loop, in order. A start that raises
        stops the engine starting."""
        if self._wake is not None:
            self._wake.bind(asyncio.get_running_loop())
        for concern in self._concerns:
            if concern.start is not None:
                await _settled(concern.start())
            self.started.append(concern.name)
        for concern in self._concerns:
            cadence = concern.cadence
            if isinstance(cadence, Loop):
                task = self._loops.start(
                    concern.name,
                    cadence.run,
                    passes=cadence.passes,
                    stalls_after=cadence.stalls_after,
                )
            elif isinstance(cadence, Every):
                task = self._loops.start(
                    concern.name,
                    partial(_every, cadence, self._wake),
                    stalls_after=cadence.stalls_after,
                    pauses=cadence.pauses,
                )
            elif isinstance(cadence, Passes):
                task = self._loops.start(concern.name, self._passes)
            else:
                continue
            self._running[concern.name] = task

    async def stop(self, *, through: str | None = None) -> None:
        """End the pass loop, then close each concern not yet closed in reverse order: its loop
        cancelled, then its close. With `through`, stop once that concern is closed."""
        if through is not None and through not in {c.name for c in self._concerns}:
            raise ValueError(f"no concern named {through}")
        if self._pass_loop is not None:
            await _cancel(self._running.pop(self._pass_loop, None))
        for concern in reversed(self._concerns):
            if concern.name not in self._closed:
                self._closed.add(concern.name)
                await _cancel(self._running.pop(concern.name, None))
                await _close(concern)
            if concern.name == through:
                return
        if self._wake is not None:
            self._wake.close()

    async def _passes(self) -> None:
        await run_passes(self._steps, self._clock, self._wake)


def start_order(concerns: Sequence[Concern]) -> list[Concern]:
    """`concerns` in the order they start: each after everything it needs, otherwise as listed.
    Raises ValueError naming a need no concern answers, or the concerns that need each other."""
    at = {concern.name: index for index, concern in enumerate(concerns)}
    unknown = [f"{c.name} needs {need}" for c in concerns for need in c.needs if need not in at]
    if unknown:
        raise ValueError(f"no concern by that name: {'; '.join(unknown)}")
    waiting = {concern.name: set(concern.needs) for concern in concerns}
    needed_by: dict[str, list[str]] = {name: [] for name in at}
    for concern in concerns:
        for need in concern.needs:
            needed_by[need].append(concern.name)
    ready = [at[name] for name, needs in waiting.items() if not needs]
    heapq.heapify(ready)
    ordered: list[Concern] = []
    while ready:
        concern = concerns[heapq.heappop(ready)]
        ordered.append(concern)
        for name in needed_by[concern.name]:
            waiting[name].discard(concern.name)
            if not waiting[name]:
                heapq.heappush(ready, at[name])
    if len(ordered) < len(concerns):
        circle = sorted(name for name, needs in waiting.items() if needs)
        raise ValueError(f"concerns that need each other: {', '.join(circle)}")
    return ordered


async def _run_one_pass(
    steps: Sequence[tuple[str, EveryPass]], clock: Clock, failures: dict[str, str]
) -> float:
    now = clock().timestamp()
    for name, step in steps:
        try:
            await _settled(step.tick(now))
            failures.pop(name, None)
        except Exception as error:
            if failures.get(name) != repr(error):
                logger.exception("the pass's %s step failed; the next pass retries", name)
            failures[name] = repr(error)
    passed()
    return now


@dataclass(frozen=True)
class _PassWait:
    due_at: float | None
    seen_version: int
    seen_forced: int
    last_sweep: float
    has_failures: bool


async def _wait_for_wake(wake: WakeQueue, clock: Clock, state: _PassWait) -> None:
    fast_mode = PASS_EVERY < _DEFAULT_PASS_EVERY
    check_every = PASS_EVERY if state.has_failures or fast_mode else EXTERNAL_CHECK_EVERY
    sweep_every = PASS_EVERY * 4 if fast_mode else IDLE_SWEEP_EVERY
    while True:
        if wake.forced != state.seen_forced:
            return
        if wake.version != state.seen_version:
            await wake.coalesce_pass(state.seen_forced, PASS_EVERY)
            return
        now = clock().timestamp()
        if state.due_at is not None and now >= state.due_at:
            return
        mono = time.monotonic()  # real clock: idle safety-sweep interval
        if mono - state.last_sweep >= sweep_every:
            return
        timeout = min(check_every, max(0.0, sweep_every - (mono - state.last_sweep)))
        if state.due_at is not None:
            timeout = min(timeout, max(0.0, state.due_at - now))
        timeout = max(timeout, 0.001)
        before = time.monotonic()  # real clock: measured event-loop lag
        woken = await wake.wait_for_pass(
            state.seen_version, state.seen_forced, seconds=timeout, coalesce=PASS_EVERY
        )
        if not woken:
            lag = time.monotonic() - before - timeout  # real clock: measured event-loop lag
            host_load.record_loop_lag(lag)
        passed()
        if woken or wake.poll_external():
            return


async def run_passes(
    steps: Sequence[tuple[str, EveryPass]],
    clock: Clock,
    wake: WakeQueue | None = None,
) -> None:
    """The pass loop: runs each step in order at the pass's one moment. With a `WakeQueue`, waits
    for database writes, clock moves, deadlines, or external changes instead of polling every
    `PASS_EVERY` seconds. A step that breaks is logged once and retried on the next pass."""
    failures: dict[str, str] = {}
    if wake is None or PASS_EVERY < _DEFAULT_PASS_EVERY:
        while True:
            await _run_one_pass(steps, clock, failures)
            before = time.monotonic()  # real clock: measured event-loop lag
            await asyncio.sleep(PASS_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes
            lag = time.monotonic() - before - PASS_EVERY  # real clock: measured event-loop lag
            host_load.record_loop_lag(lag)
    burst = 0
    while True:
        snap = wake.snapshot()
        seen_forced = wake.forced
        database = wake.database
        changes_before = database.total_changes if database is not None else 0
        now = await _run_one_pass(steps, clock, failures)
        changes_after = database.total_changes if database is not None else 0
        if wake.forced != seen_forced:
            burst = 0
            await asyncio.sleep(0)  # noqa: TID251 - yield event loop between forced passes
            continue
        if wake.has_external_change(snap):
            burst = 0
            await wake.coalesce_pass(seen_forced, PASS_EVERY)
            continue
        if changes_after != changes_before and burst < _MAX_SETTLE_BURST:
            burst += 1
            await wake.coalesce_pass(seen_forced, PASS_EVERY)
            continue
        burst = 0
        seen_version = wake.version
        wake.record_settled()
        due_at = wake.next_deadline(now, ready_wait=PASS_EVERY)
        last_sweep = time.monotonic()  # real clock: idle safety-sweep interval
        await _wait_for_wake(
            wake,
            clock,
            _PassWait(due_at, seen_version, seen_forced, last_sweep, bool(failures)),
        )


async def _every(every: Every, wake: WakeQueue | None = None) -> None:
    while True:
        snap = wake.snapshot() if wake is not None else (0, 0)
        try:
            await every.run()
        except Exception:
            logger.exception(every.failed)
        passed()
        wait_for = every.seconds()
        if every.wake_on_event and wake is not None:
            await wake.pace(snap, seconds=wait_for, on_tick=passed)
        else:
            await asyncio.sleep(wait_for)  # noqa: TID251 - a fixed-interval poll; tests count its passes


async def _close(concern: Concern) -> None:
    if concern.close is None:
        return
    try:
        await _settled(concern.close())
    except Exception:
        logger.exception("closing %s failed; the rest still close", concern.name)


async def _settled(result: object) -> None:
    if inspect.isawaitable(result):
        await result


async def _cancel(task: asyncio.Task[None] | None) -> None:
    if task is not None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
