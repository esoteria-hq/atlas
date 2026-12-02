"""The engine's own work (`api.engine_work`): every concern's start runs, in order, before any of
its loops runs; each pass runs the pass steps in order at one moment, a step that breaks logged
once while it keeps breaking and the rest still run; stopping ends the pass loop first and then
closes every concern in reverse order, a close that breaks never keeping the rest open."""

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from atlas.api import engine_work
from atlas.api.background_loops import BackgroundLoops
from atlas.api.engine_work import PASSES, Concern, EngineWork, Every, EveryPass, Loop
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def quick_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_work, "PASS_EVERY", 0.01)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))


async def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline, "never happened"
        await asyncio.sleep(0.005)


def _waits_forever(happened: list[str], name: str) -> Loop:
    async def run() -> None:
        happened.append(f"{name} loop")
        try:
            await asyncio.Event().wait()
        finally:
            happened.append(f"{name} loop stopped")

    return Loop(run)


async def test_every_start_runs_in_order_before_any_loop_runs(clock: MovableClock) -> None:
    happened: list[str] = []

    async def reads_a_file() -> None:
        await asyncio.sleep(0.01)
        happened.append("b start")

    work = EngineWork(
        BackgroundLoops(),
        [
            Concern(
                "a", start=lambda: happened.append("a start"), cadence=_waits_forever(happened, "a")
            ),
            Concern("b", start=reads_a_file),
            Concern("c", cadence=_waits_forever(happened, "c")),
        ],
        clock,
    )

    await work.start()
    await _until(lambda: "c loop" in happened)

    assert happened == ["a start", "b start", "a loop", "c loop"]
    await work.stop()


async def test_each_pass_runs_its_steps_in_order_at_the_passs_one_moment(
    clock: MovableClock,
) -> None:
    seen: list[tuple[str, float]] = []

    def step(name: str) -> EveryPass:
        return EveryPass(lambda now: seen.append((name, now)))

    async def takes_up_work(now: float) -> None:
        await asyncio.sleep(0)
        seen.append(("ready work", now))

    work = EngineWork(
        BackgroundLoops(),
        [
            Concern("heartbeat", cadence=step("heartbeat")),
            Concern("task_recovery", cadence=PASSES),
            Concern("rounds", cadence=step("rounds")),
            Concern("ready work", cadence=EveryPass(takes_up_work)),
        ],
        clock,
    )
    await work.start()
    await _until(lambda: len(seen) >= 3)
    clock.now += timedelta(hours=1)
    later = clock.now.timestamp()
    await _until(lambda: ("ready work", later) in seen)
    await work.stop()

    passes = [seen[at : at + 3] for at in range(0, len(seen) - len(seen) % 3, 3)]
    assert all(
        [name for name, _ in each] == ["heartbeat", "rounds", "ready work"] for each in passes
    )
    assert all(len({now for _, now in each}) == 1 for each in passes)
    assert passes[-1][0][1] == later


async def test_a_step_that_breaks_is_logged_once_and_the_rest_still_run(
    clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    after: list[float] = []

    def breaks(_now: float) -> None:
        raise RuntimeError("a bug in Atlas")

    loops = BackgroundLoops()
    work = EngineWork(
        loops,
        [
            Concern("task_recovery", cadence=PASSES),
            Concern("stuck_fixes", cadence=EveryPass(breaks)),
            Concern("quotes", cadence=EveryPass(after.append)),
        ],
        clock,
    )
    caplog.set_level(logging.ERROR, logger="atlas.api.engine_work")
    await work.start()
    await _until(lambda: len(after) >= 5)
    [recovery] = loops.health()
    await work.stop()

    logged = [record for record in caplog.records if record.name == "atlas.api.engine_work"]
    assert len(logged) == 1
    assert "stuck_fixes" in logged[0].getMessage()
    assert (recovery.name, recovery.state, recovery.restarts) == ("task_recovery", "running", 0)


async def test_an_every_that_breaks_runs_again_after_its_wait(
    clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    runs: list[int] = []

    async def cleanup() -> None:
        runs.append(len(runs))
        if len(runs) == 1:
            raise RuntimeError("database is locked")

    loops = BackgroundLoops()
    work = EngineWork(
        loops,
        [Concern("cloud_upkeep", cadence=Every(lambda: 0.01, cleanup, failed="the upkeep failed"))],
        clock,
    )
    caplog.set_level(logging.ERROR, logger="atlas.api.engine_work")
    await work.start()
    await _until(lambda: len(runs) >= 3)
    [upkeep] = loops.health()
    await work.stop()

    assert [record.getMessage() for record in caplog.records] == ["the upkeep failed"]
    assert (upkeep.state, upkeep.restarts) == ("running", 0)


async def test_stopping_ends_the_pass_loop_first_then_closes_in_reverse_order(
    clock: MovableClock,
) -> None:
    happened: list[str] = []
    loops = BackgroundLoops()

    def closing(name: str) -> Callable[[], None]:
        def close() -> None:
            running = {loop.name for loop in loops.health()}
            happened.append(
                f"{name} closed{' (passes going)' if 'task_recovery' in running else ''}"
            )

        return close

    async def closes_slowly() -> None:
        await asyncio.sleep(0.01)
        happened.append("b closed")

    work = EngineWork(
        loops,
        [
            Concern("a", cadence=_waits_forever(happened, "a"), close=closing("a")),
            Concern("task_recovery", cadence=PASSES),
            Concern("b", close=closes_slowly),
            Concern("c", cadence=_waits_forever(happened, "c"), close=closing("c")),
            Concern("upkeep", cadence=EveryPass(lambda _now: None)),
        ],
        clock,
    )
    await work.start()
    await _until(lambda: "c loop" in happened)
    happened.clear()

    await work.stop()

    assert happened == ["c loop stopped", "c closed", "b closed", "a loop stopped", "a closed"]
    assert loops.health() == []


async def test_stopping_through_a_concern_closes_only_those_after_it_and_each_closes_once(
    clock: MovableClock,
) -> None:
    closed: list[str] = []
    work = EngineWork(
        BackgroundLoops(),
        [
            Concern("desk", close=lambda: closed.append("desk")),
            Concern("restart_yield", close=lambda: closed.append("restart_yield")),
            Concern("cloud_upkeep", close=lambda: closed.append("cloud_upkeep")),
        ],
        clock,
    )
    await work.start()

    await work.stop(through="restart_yield")
    assert closed == ["cloud_upkeep", "restart_yield"]
    await work.stop(through="restart_yield")
    await work.stop()
    await work.stop()

    assert closed == ["cloud_upkeep", "restart_yield", "desk"]


async def test_a_close_that_breaks_is_logged_and_the_rest_still_close(
    clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    closed: list[str] = []

    async def breaks() -> None:
        raise RuntimeError("the side call hung up")

    work = EngineWork(
        BackgroundLoops(),
        [
            Concern("sessions", close=lambda: closed.append("sessions")),
            Concern("memory_upkeep", close=breaks),
        ],
        clock,
    )
    caplog.set_level(logging.ERROR, logger="atlas.api.engine_work")
    await work.start()

    await work.stop()

    assert closed == ["sessions"]
    assert ["memory_upkeep" in record.getMessage() for record in caplog.records] == [True]


def test_a_name_registered_twice_or_a_pass_step_with_no_pass_loop_is_refused(
    clock: MovableClock,
) -> None:
    with pytest.raises(ValueError, match="rounds"):
        EngineWork(BackgroundLoops(), [Concern("rounds"), Concern("rounds")], clock)
    with pytest.raises(ValueError, match="pass loop"):
        EngineWork(BackgroundLoops(), [Concern("rounds", cadence=EveryPass(print))], clock)


async def test_each_concern_starts_after_and_closes_before_what_it_needs_wherever_it_is_listed(
    clock: MovableClock,
) -> None:
    happened: list[str] = []

    def concern(name: str, *needs: str) -> Concern:
        return Concern(
            name,
            start=lambda: happened.append(f"{name} start"),
            close=lambda: happened.append(f"{name} close"),
            needs=needs,
        )

    work = EngineWork(
        BackgroundLoops(),
        [concern("rounds", "agent"), concern("agent", "database"), concern("database")],
        clock,
    )
    await work.start()
    await work.stop()

    assert happened == [
        "database start",
        "agent start",
        "rounds start",
        "rounds close",
        "agent close",
        "database close",
    ]
    assert work.started == ["database", "agent", "rounds"]
    assert work.closed == ["rounds", "agent", "database"]


def test_a_need_no_concern_answers_or_concerns_that_need_each_other_are_refused(
    clock: MovableClock,
) -> None:
    with pytest.raises(ValueError, match="rounds needs agent"):
        EngineWork(BackgroundLoops(), [Concern("rounds", needs=("agent",))], clock)
    with pytest.raises(ValueError, match="agent, desk"):
        EngineWork(
            BackgroundLoops(),
            [Concern("agent", needs=("desk",)), Concern("desk", needs=("agent",))],
            clock,
        )
