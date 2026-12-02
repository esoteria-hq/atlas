"""The engine's services and its own background work, run from one list of concerns (`own_work`
builds it): each registered once by name with what it needs (other concerns, by name), what it
does as the engine starts, when it runs (each pass of the pass loop, every so many seconds, or as
a loop of its own) and how it closes. The start order is the list's order sorted so that each
concern comes after everything it needs (the list's order breaks only ties); starting runs every
concern's start in that order, then starts every loop in it under `BackgroundLoops`'
supervision; stopping ends the pass loop first, so no new work is taken up, then closes every
concern in reverse, so each closes before anything it needs. The pass loop's steps run in the
list's own order. A pass step, an `Every` run or a close that breaks is logged and the others go
on (docs/adr/2026-11-09-engine-services-declare-what-they-need.md)."""

import asyncio
import heapq
import inspect
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial

from atlas.api.background_loops import BackgroundLoops, passed
from atlas.harness.agent import Clock

logger = logging.getLogger(__name__)

# Seconds between the pass loop's passes, when due work starts and leases are renewed; tests
# shorten it, so they don't wait out a pass for every task they start.
PASS_EVERY = 0.5


@dataclass(frozen=True)
class EveryPass:
    """A step of every pass of the pass loop, given the pass's moment (epoch seconds), in the
    list's order; an awaitable it returns is awaited before the next step."""

    tick: Callable[[float], object]


@dataclass(frozen=True)
class Every:
    """A loop of its own: `run`, then `seconds()` later again; a run that raises is logged with
    `failed` and the next still comes. `stalls_after` and `pauses` are `BackgroundLoops.start`'s."""

    seconds: Callable[[], float]
    run: Callable[[], Awaitable[object]]
    failed: str
    stalls_after: float | None = None
    pauses: bool = True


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

    def __init__(self, loops: BackgroundLoops, concerns: Sequence[Concern], clock: Clock) -> None:
        twice = [name for name, count in Counter(c.name for c in concerns).items() if count > 1]
        if twice:
            raise ValueError(f"concerns registered twice: {', '.join(twice)}")
        passes = [c.name for c in concerns if isinstance(c.cadence, Passes)]
        steps = [(c.name, c.cadence) for c in concerns if isinstance(c.cadence, EveryPass)]
        if len(passes) > 1 or (steps and not passes):
            raise ValueError("every-pass concerns need exactly one pass loop (PASSES)")
        self._loops, self._concerns, self._clock = loops, start_order(concerns), clock
        self._steps = steps
        self._pass_loop = passes[0] if passes else None
        self._running: dict[str, asyncio.Task[None]] = {}
        self._closed: set[str] = set()
        self.started: list[str] = []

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
                    partial(_every, cadence),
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

    async def _passes(self) -> None:
        # Looked up as it starts, so a test can stand in for the pass loop.
        await run_passes(self._steps, self._clock)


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


async def run_passes(steps: Sequence[tuple[str, EveryPass]], clock: Clock) -> None:
    """The pass loop: every `PASS_EVERY` seconds, each step at the pass's one moment. A step
    that breaks is logged (once while it keeps breaking the same way) and the rest still run;
    the next pass tries it again."""
    failures: dict[str, str] = {}
    while True:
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
        await asyncio.sleep(PASS_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


async def _every(every: Every) -> None:
    while True:
        try:
            await every.run()
        except Exception:
            logger.exception(every.failed)
        passed()
        await asyncio.sleep(every.seconds())  # noqa: TID251 - a fixed-interval poll; tests count its passes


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
