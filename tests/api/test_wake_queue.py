"""Event-driven wake-up queue (`api.wake_queue`) and database write subscriptions (`store.db`)."""

import asyncio
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from atlas import config, paths
from atlas.api import engine_work, financial
from atlas.api.background_loops import BackgroundLoops
from atlas.api.engine_work import PASSES, Concern, EngineWork, EveryPass
from atlas.api.live_sessions import LiveSessions
from atlas.api.wake_queue import WakeQueue, next_pass_deadline
from atlas.harness.agent import Agent
from atlas.store import db
from atlas.store.event_numbers import StoredEventNumbers
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("delay", [1, -1])
async def test_financial_retry_sets_the_idle_wait_even_after_restart(
    monkeypatch: pytest.MonkeyPatch, delay: int
) -> None:
    clock = MovableClock(datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    with closing(db.connect()) as database:
        database.execute(
            "INSERT INTO financial_cards (card_key, kind, card_id, seed, state, retry_at) "
            "VALUES ('execution:t1', 'execution', 't1', '{}', 'retry', ?)",
            (clock().timestamp() + delay,),
        )
        sessions = LiveSessions(numbers=StoredEventNumbers(database), clock=clock)
        agent = Agent(database, None, language_model=config.language_model(), profile="dana")
        wake = WakeQueue(database, clock)
        pace = AsyncMock(side_effect=StopAsyncIteration)
        monkeypatch.setattr(wake, "pace", pace)
        wake.bind(asyncio.get_running_loop())
        try:
            with pytest.raises(StopAsyncIteration):
                await financial.recover(agent, database, clock, sessions)
            assert pace.await_args is not None
            wait = pace.await_args.kwargs["seconds"]
            if delay > 0:
                assert wait == delay
            else:
                assert 0 < wait <= 0.25
        finally:
            wake.close()
            await agent.aclose()


@pytest.mark.parametrize("failure", [False, True], ids=["worker-commit", "step-failure"])
async def test_one_timeout_is_enough_to_revisit_a_pass_interrupted_after_its_read(
    monkeypatch: pytest.MonkeyPatch, failure: bool
) -> None:
    monkeypatch.setattr(engine_work, "PASS_EVERY", 0.5)
    clock = MovableClock(datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    reads: list[int] = []
    with closing(db.connect()) as database, closing(sqlite3.connect(paths.database())) as worker:

        def read(_now: float) -> None:
            reads.append(database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
            if len(reads) == 1:
                if failure:
                    raise RuntimeError("interrupted step")
                worker.execute(
                    "INSERT INTO sessions (id,source,title,model,started_at,last_activity_at) "
                    "VALUES ('worker','chat','Chat','gpt-5',1,1)"
                )
                worker.commit()

        wake = WakeQueue(database, clock)
        wait = AsyncMock(side_effect=[False, StopAsyncIteration])
        monkeypatch.setattr(wake, "wait_for_pass", wait)
        wake.bind(asyncio.get_running_loop())
        try:
            with pytest.raises(StopAsyncIteration):
                await engine_work.run_passes([("read", EveryPass(read))], clock, wake)
            assert reads == ([0, 0] if failure else [0, 1])
            assert wait.await_args_list[0].kwargs["seconds"] <= (0.5 if failure else 5.0)
            assert wait.await_args_list[1].kwargs["seconds"] == engine_work.EXTERNAL_CHECK_EVERY
        finally:
            wake.close()


async def test_idle_pass_loop_sleeps_until_db_write_then_wakes_immediately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine_work, "PASS_EVERY", 0.5)
    clock = MovableClock(datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    seen: list[float] = []
    with closing(db.connect()) as database:
        wake = WakeQueue(database, clock)
        work = EngineWork(
            BackgroundLoops(),
            [
                Concern("task_recovery", cadence=PASSES),
                Concern("probe", cadence=EveryPass(seen.append)),
            ],
            clock,
            wake=wake,
        )
        await work.start()
        try:
            await asyncio.to_thread(until, lambda: len(seen) == 1)
            assert await asyncio.to_thread(quiet_for, 0.75, lambda: len(seen) > 1)
            with db.transaction(database):
                database.execute(
                    "INSERT INTO sessions (id, source, title, model, started_at, last_activity_at) "
                    "VALUES (?, 'chat', ?, 'gpt-5', ?, ?)",
                    ("s1", "Chat", 1.0, 1.0),
                )
            await asyncio.to_thread(until, lambda: len(seen) >= 2)
        finally:
            await work.stop()


async def test_cross_connection_commit_and_movable_clock_wake_immediately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine_work, "PASS_EVERY", 0.5)
    clock = MovableClock(datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    seen: list[float] = []
    with closing(db.connect()) as database:
        wake = WakeQueue(database, clock)
        work = EngineWork(
            BackgroundLoops(),
            [
                Concern("task_recovery", cadence=PASSES),
                Concern("probe", cadence=EveryPass(seen.append)),
            ],
            clock,
            wake=wake,
        )
        await work.start()
        try:
            await asyncio.to_thread(until, lambda: len(seen) == 1)
            with closing(db.connect()) as other, db.transaction(other):
                other.execute(
                    "INSERT INTO sessions (id, source, title, model, started_at, "
                    "last_activity_at) VALUES (?, 'chat', ?, 'gpt-5', ?, ?)",
                    ("s2", "Other", 1.0, 1.0),
                )
            await asyncio.to_thread(until, lambda: len(seen) >= 2)

            before = len(seen)
            later = clock.now + timedelta(hours=1)
            moved = threading.Thread(target=setattr, args=(clock, "now", later))
            moved.start()
            moved.join()
            await asyncio.to_thread(
                until, lambda: len(seen) > before and seen[-1] == later.timestamp()
            )
        finally:
            await work.stop()


async def test_zero_row_transaction_does_not_wake_and_external_process_write_is_detected() -> None:
    clock = MovableClock(datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    calls: list[int] = []
    with closing(db.connect()) as database:
        unsub = db.subscribe(database, lambda: calls.append(1))
        try:
            with db.transaction(database):
                database.execute("SELECT 1").fetchone()
            assert calls == []

            database.execute(
                "INSERT INTO sessions (id, source, title, model, started_at, last_activity_at) "
                "VALUES (?, 'chat', ?, 'gpt-5', ?, ?)",
                ("s3", "AutoCommit", 1.0, 1.0),
            )
            assert len(calls) == 1
        finally:
            unsub()

        wake = WakeQueue(database, clock)
        wake.bind(asyncio.get_running_loop())
        try:
            assert not wake.poll_external()
            with closing(sqlite3.connect(paths.database())) as external:
                external.execute(
                    "INSERT INTO sessions (id, source, title, model, started_at, last_activity_at) "
                    "VALUES (?, 'chat', ?, 'gpt-5', ?, ?)",
                    ("s4", "ExternalWorker", 1.0, 1.0),
                )
                external.commit()
            assert wake.poll_external()
            assert not wake.poll_external()

            paths.credentials_dir().mkdir(parents=True, exist_ok=True)
            (paths.credentials_dir() / "graph-event-probe.json").write_text("{}")
            assert wake.poll_external()
            assert not wake.poll_external()
        finally:
            wake.close()


async def test_sibling_coroutine_wakes_without_self_waking_and_coalesce_holds_across_burst() -> (
    None
):
    clock = MovableClock(datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    with closing(db.connect()) as database:
        wake = WakeQueue(database, clock)
        wake.bind(asyncio.get_running_loop())
        try:
            snap = wake.snapshot()
            wake.signal()
            assert not wake.has_external_change(snap), "own task commit must not self-wake"

            async def sibling() -> None:
                wake.signal()

            await asyncio.create_task(sibling())
            assert wake.has_external_change(snap), "sibling task commit must wake this loop"

            forced = wake.forced
            t0 = time.monotonic()

            async def burst() -> None:
                await asyncio.sleep(0.01)
                wake.signal()
                await asyncio.sleep(0.01)
                wake.signal()

            burst_task = asyncio.create_task(burst())
            await wake.coalesce_pass(forced, 0.08)
            elapsed = time.monotonic() - t0
            await burst_task
            assert elapsed >= 0.06, f"DB commits must not cut coalesce_pass short ({elapsed:.3f}s)"

            forced = wake.forced
            t1 = time.monotonic()

            async def force_soon() -> None:
                await asyncio.sleep(0.01)
                wake.force_pass()

            force_task = asyncio.create_task(force_soon())
            await wake.coalesce_pass(forced, 0.5)
            elapsed_forced = time.monotonic() - t1
            await force_task
            assert elapsed_forced < 0.15, "force_pass must cut coalesce_pass short"
        finally:
            wake.close()


async def test_scheduled_deadline_wakes_on_time_without_further_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine_work, "PASS_EVERY", 0.5)
    start = datetime.now(UTC)

    def real_clock() -> datetime:
        return datetime.now(UTC)

    seen: list[float] = []
    with closing(db.connect()) as database:
        due = start.timestamp() + 0.15
        with db.transaction(database):
            database.execute(
                "INSERT INTO sessions (id, source, title, model, started_at, last_activity_at) "
                "VALUES (?, 'chat', ?, 'gpt-5', ?, ?)",
                ("s5", "Retry", 1.0, 1.0),
            )
            database.execute(
                "INSERT INTO tasks (id, session_id, message_id, instruction, trigger, toolset, "
                "status, wait_reason, created_at, updated_at) "
                "VALUES ('t1', 's5', 'm1', 'hi', 'chat', 'chat', 'waiting', 'provider', 1.0, 1.0)"
            )
            database.execute(
                "INSERT INTO task_retries (task_id, attempts, next_at) VALUES ('t1', 1, ?)",
                (due,),
            )
        assert (
            next_pass_deadline(database, start.timestamp(), active_ids=frozenset(), ready_wait=0.5)
            == due
        )

        wake = WakeQueue(database, real_clock)
        work = EngineWork(
            BackgroundLoops(),
            [
                Concern("task_recovery", cadence=PASSES),
                Concern("probe", cadence=EveryPass(seen.append)),
            ],
            real_clock,
            wake=wake,
        )
        await work.start()
        try:
            await asyncio.to_thread(until, lambda: any(ts >= due for ts in seen))
        finally:
            await work.stop()
