"""Waiting on the engine's background loops in a test for whole passes of a loop rather than real
time (`Passes`, `engine_passes`, `engine_acted`), moving the clock no faster than a running task's
lease is renewed (`move_clock`, `wait_out`), and the count of a card's notifications."""

import asyncio
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas.api import brief_delivery, engine_work, rolodex_envelopes, task_recovery, wake_queue
from atlas.store import db, tasks
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.runs_due import Settle
from tests.waits import HANG_GUARD, until

LEASE_SAFE_STEP = timedelta(seconds=tasks.LEASE / 3)
"""The furthest a test moves the clock at once while a run holds a lease: a third of a task's
lease, which outlives two such moves with no renewal between."""


def running_leases(now: float) -> list[float]:
    """When each running task's lease ends, of those still held at `now`."""
    with closing(db.connect()) as database:
        return [
            end
            for (end,) in database.execute(
                "SELECT lease_until FROM tasks WHERE status='running' AND lease_until>?", (now,)
            )
        ]


def move_clock(
    clock: MovableClock,
    to: datetime,
    leases: Callable[[float], list[float]] = running_leases,
) -> None:
    """Moves the clock to `to` as time passes for a run holding a lease (`leases`, by default each
    running task's): at once while none is held, else a `LEASE_SAFE_STEP` at a time, each once
    every lease outlives it. Fails, after `HANG_GUARD` and naming the lease, a move no renewal makes
    safe: a run that stopped renewing its lease, or renews it for less than a step."""
    while clock.now < to:
        if not leases(clock.now.timestamp()):
            clock.now = to
            return
        clock.now = _outlived_step(clock, to, leases)


def _outlived_step(
    clock: MovableClock, to: datetime, leases: Callable[[float], list[float]]
) -> datetime:
    """The clock's next `LEASE_SAFE_STEP` toward `to`, once every lease outlives it. Fails naming
    the leases no renewal carried past the step."""
    step = min(to, clock.now + LEASE_SAFE_STEP)

    def every_lease_outlives_the_step() -> bool:
        return all(end > step.timestamp() for end in leases(clock.now.timestamp()))

    try:
        until(every_lease_outlives_the_step)
    except AssertionError:
        short = [end for end in leases(clock.now.timestamp()) if end <= step.timestamp()]
        raise AssertionError(
            f"a running task's lease was not renewed past the clock's move to {step:%H:%M:%S} in "
            f"{HANG_GUARD:.0f} s (leases end at "
            f"{', '.join(f'{datetime.fromtimestamp(end, UTC):%H:%M:%S}' for end in short)}): "
            "its run stopped renewing it, or renews it for less than a step"
        ) from None
    return step


async def wait_out(clock: MovableClock, seconds: float) -> None:
    """A provider's wait of `seconds`, on the engine's own loop: the clock moved on a
    `LEASE_SAFE_STEP` at a time, each lasting three of the pass loop's passes, which renew the
    waiting run's lease."""
    left = timedelta(seconds=seconds)
    while left > timedelta(0):
        step = min(LEASE_SAFE_STEP, left)
        clock.now += step
        left -= step
        await asyncio.sleep(engine_work.PASS_EVERY * 3)


def notifications_of(task_id: str) -> int:
    """How many notifications were recorded for the card `task_id`, claimed or not."""
    with closing(db.connect()) as database:
        return database.execute(
            "SELECT count(*) FROM task_notifications WHERE task_id=?", (task_id,)
        ).fetchone()[0]


def brief_passes(monkeypatch: pytest.MonkeyPatch, part: str) -> "Passes":
    """The brief delivery loop's passes, counted by `part` (the function each pass calls for it:
    `morning`, `premeetings`, `postmeetings`), each 50 ms from the last rather than half a second,
    so a test that waits whole passes for each clock move waits a tenth as long."""
    monkeypatch.setattr(brief_delivery, "PASS_EVERY", 0.05)
    return Passes(monkeypatch, f"atlas.api.brief_delivery.{part}")


def engine_passes(fake: FakeOpenAI, more: int = 2) -> None:
    """Until the engine's pass loop has ended `more` passes from now, the first of which may have
    begun before now, so every step of a whole pass (due work taken up, waiting cards and runs
    woken) has seen what the test just did."""
    settle = fake.settle
    assert isinstance(settle, Settle)
    assert settle.engine.passes(more), "no engine is making passes"


def engine_acted(fake: FakeOpenAI) -> None:
    """Until the engine's pass loop has seen what the test just did and each run it started then
    has called the model and ended (`FakeOpenAI.settle`), so the test can assert what didn't
    happen: a run nothing scripted a reply for still calls the model, failing."""
    engine_passes(fake)
    settle = fake.settle
    assert settle is not None
    settle()


def cloud_upkeep_passes(monkeypatch: pytest.MonkeyPatch) -> "Passes":
    """The cloud computer's upkeep passes (Stops owed, coding jobs and commands followed, tokens
    renewed), each a tenth of a second from the last rather than half a second."""
    monkeypatch.setattr(task_recovery, "UPKEEP_EVERY", 0.1)
    return Passes(monkeypatch, "atlas.api.task_recovery._upkeep")


def envelope_passes(monkeypatch: pytest.MonkeyPatch) -> "Passes":
    """The envelope reader's passes, each 50 ms from the last rather than a second."""
    monkeypatch.setattr(rolodex_envelopes, "_IDLE", 0.05)
    return Passes(monkeypatch, "atlas.api.rolodex_envelopes.passed")


class Passes:
    """Counts a loop's passes by the function it calls once a pass (`target`, as a dotted path),
    so a test can let the loop see the clock where it is before asserting nothing more happened."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, target: str) -> None:
        module, _, name = target.rpartition(".")
        called = getattr(__import__(module, fromlist=[name]), name)
        self.count = 0

        def counted(*args: Any, **kwargs: Any) -> Any:
            try:
                return called(*args, **kwargs)
            finally:
                self.count += 1

        monkeypatch.setattr(target, counted)

    def wait(self, more: int = 2) -> None:
        """Until the loop has made `more` whole passes from now."""
        start = self.count

        def reached() -> bool:
            if self.count >= start + more:
                return True
            wake_queue.signal_all()
            return False

        until(reached)
