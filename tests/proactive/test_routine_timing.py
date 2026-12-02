"""When a routine's run starts around its time (`UpdateRoutine`'s timing): an exact routine's at
its time, a flexible one's within earlyMinutes before to lateMinutes after it (15 each unless it
says otherwise, the window never more than half the time between runs), picked the same at every
tick, and a schedule's shorthand kept as its cron."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.proactive.schedules import cron_of, next_run, starts_at
from atlas.store import routines, tasks
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI

# Monday 2 November 2026, 08:00 UTC.
EIGHT = datetime(2026, 11, 2, 8, 0, tzinfo=UTC).timestamp()
MINUTE = 60


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna",
            effort=Efforts(
                run="high",
                compression_summary="high",
                memory_upkeep="high",
                title="none",
                rolodex="low",
                vision="medium",
            ),
            compress_at_tokens=250_000,
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(EIGHT, UTC),
    )


def _saved(
    database: sqlite3.Connection,
    timing: routines.Timing | None,
    *,
    schedule: str = "0 8 * * *",
    routine_id: str = "morning",
    next_at: float = EIGHT,
) -> routines.Routine:
    return routines.save(
        database,
        routine_id=routine_id,
        name="Morning check",
        instruction="Check my pipeline",
        schedule=schedule,
        timezone="UTC",
        enabled=True,
        next_at=next_at,
        now=next_at - 3600,
        trigger_json=f'{{"kind": "schedule", "cron": "{schedule}", "timezone": null}}',
        timing=timing,
    )


def _runs(database: sqlite3.Connection, routine: routines.Routine) -> int:
    return len(routines.runs(database, routine.id))


def test_an_exact_routine_starts_at_its_minute_and_not_before(
    database: sqlite3.Connection, agent: Agent
) -> None:
    routine = _saved(database, routines.EXACT)

    scheduler.tick(agent, database, EIGHT - 1)
    assert _runs(database, routine) == 0

    scheduler.tick(agent, database, EIGHT)
    assert _runs(database, routine) == 1
    moved = routines.find(database, routine.id)
    assert moved is not None and moved.next_at == EIGHT + 24 * 3600


def test_a_routine_saved_before_timing_runs_exact(database: sqlite3.Connection) -> None:
    routine = _saved(database, None)

    assert routine.saved_timing == routines.EXACT
    assert starts_at(routine) == EIGHT


def test_a_flexible_routine_starts_within_its_window_and_the_same_at_every_look(
    database: sqlite3.Connection,
) -> None:
    starts = [starts_at(_saved(database, routines.FLEXIBLE, routine_id=f"r{n}")) for n in range(20)]

    assert all(s is not None and EIGHT - 15 * MINUTE <= s <= EIGHT + 15 * MINUTE for s in starts)
    # Spread across the window, not all at one moment.
    assert len(set(starts)) > 1
    again = routines.find(database, "r0")
    assert again is not None and starts_at(again) == starts[0]


def test_flexible_with_late_minutes_0_is_ready_by_its_time(
    database: sqlite3.Connection, agent: Agent
) -> None:
    routine = _saved(database, routines.Timing("flexible", 30, 0))
    start = starts_at(routine)
    assert start is not None and EIGHT - 30 * MINUTE <= start <= EIGHT

    scheduler.tick(agent, database, EIGHT)

    assert _runs(database, routine) == 1


def test_a_run_that_starts_early_moves_on_to_the_next_time_and_runs_once(
    database: sqlite3.Connection, agent: Agent
) -> None:
    routine = _saved(database, routines.Timing("flexible", 20, 0))
    start = starts_at(routine)
    assert start is not None and start <= EIGHT

    scheduler.tick(agent, database, start)
    scheduler.tick(agent, database, EIGHT)

    assert _runs(database, routine) == 1
    moved = routines.find(database, routine.id)
    assert moved is not None and moved.next_at == EIGHT + 24 * 3600


def test_the_window_is_never_more_than_half_the_time_between_runs(
    database: sqlite3.Connection,
) -> None:
    hourly = [
        starts_at(
            _saved(
                database,
                routines.Timing("flexible", 60, 60),
                schedule="0 * * * *",
                routine_id=f"h{n}",
            )
        )
        for n in range(20)
    ]

    assert all(s is not None and EIGHT - 15 * MINUTE <= s <= EIGHT + 15 * MINUTE for s in hourly)


def test_a_flexible_run_picked_more_than_an_hour_late_runs_at_its_start(
    database: sqlite3.Connection, agent: Agent
) -> None:
    midnight = EIGHT - 8 * 3600
    late = [
        (routine, start)
        for n in range(20)
        if (
            start := starts_at(
                routine := _saved(
                    database,
                    routines.Timing("flexible", 15, 120),
                    schedule=cron_of("@daily"),
                    routine_id=f"d{n}",
                    next_at=midnight,
                )
            )
        )
        is not None
        and start > midnight + 3600
    ]
    assert late

    for routine, start in late:
        scheduler.tick(agent, database, start)

        assert _runs(database, routine) == 1
        assert routines.skipped(database, routine.id) == []


def test_a_retry_moved_earlier_starts_at_its_time_after_the_failed_run(
    database: sqlite3.Connection, agent: Agent
) -> None:
    nine, ten = EIGHT + 3600, EIGHT + 2 * 3600
    retry = ten + 10 * MINUTE
    saved = [
        _saved(database, routines.FLEXIBLE, schedule="0 9 * * *", routine_id=f"r{n}", next_at=nine)
        for n in range(20)
    ]
    for minute in range(-15, 16):
        scheduler.tick(agent, database, nine + minute * MINUTE)
    # At 10:00 each run, failing, sets its routine's next run to 10:10 (`next_run`, at least five
    # minutes from now) and finishes at 10:05.
    for routine in saved:
        routines.advance(database, routine.id, retry)
    for minute in range(5):
        scheduler.tick(agent, database, ten + minute * MINUTE)
    for routine in saved:
        tasks.fail(
            database, routines.runs(database, routine.id)[0].id, "It failed.", now=ten + 5 * MINUTE
        )
    for minute in range(5, 10):
        scheduler.tick(agent, database, ten + minute * MINUTE)
    assert [_runs(database, routine) for routine in saved] == [1] * len(saved)

    for minute in range(16):
        scheduler.tick(agent, database, retry + minute * MINUTE)

    for routine in saved:
        assert routines.skipped(database, routine.id) == []
        assert _runs(database, routine) == 2
        moved = routines.find(database, routine.id)
        assert moved is not None and moved.next_at == nine + 24 * 3600


@pytest.mark.parametrize(
    ("written", "cron"),
    [
        ("@hourly", "0 * * * *"),
        ("@daily", "0 0 * * *"),
        ("@weekly", "0 0 * * 0"),
        ("@every 2h", "0 */2 * * *"),
        ("@every 15m", "*/15 * * * *"),
        ("@every 1d", "0 0 * * *"),
        ("0 8 * * *", "0 8 * * *"),
    ],
)
def test_a_schedules_shorthand_is_kept_as_its_cron(written: str, cron: str) -> None:
    assert cron_of(written) == cron
    next_run(cron_of(written), "UTC", EIGHT)


def test_an_every_no_cron_can_keep_is_refused() -> None:
    with pytest.raises(ValueError, match="divide"):
        cron_of("@every 7h")
