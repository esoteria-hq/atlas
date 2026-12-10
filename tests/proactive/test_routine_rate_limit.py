"""Sub-5-minute schedule rejection and rolling hourly routine run rate cap."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.proactive import routine_dispatch
from atlas.proactive.schedules import cron_of
from atlas.store import routine_rate_limit, routines
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC).timestamp()


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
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
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


def _saved_routine(
    database: sqlite3.Connection, routine_id: str, *, next_at: float = NOW
) -> routines.Routine:
    return routines.save(
        database,
        routine_id=routine_id,
        name=f"Routine {routine_id}",
        instruction="Check updates",
        schedule="*/5 * * * *",
        timezone="UTC",
        enabled=True,
        next_at=next_at,
        now=NOW - 600,
        trigger_json='{"kind": "schedule", "cron": "*/5 * * * *", "timezone": null}',
    )


@pytest.mark.parametrize("bad", ["@every 1m", "@every 2m", "@every 3m", "@every 4m"])
def test_cron_of_rejects_sub_five_minute_intervals(bad: str) -> None:
    with pytest.raises(ValueError, match="5 minutes"):
        cron_of(bad)


def test_cron_of_accepts_five_minute_interval() -> None:
    assert cron_of("@every 5m") == "*/5 * * * *"


def test_rolling_hourly_rate_cap_blocks_bursts_and_recovers_after_window(
    database: sqlite3.Connection, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(routine_rate_limit.ENV_MAX_RUNS_PER_HOUR, "3")
    agent = _agent(database, fake_openai)

    admitted = [
        routine_dispatch.enqueue(agent, database, _saved_routine(database, f"r-{i}"), NOW + i)
        for i in range(5)
    ]

    assert [a.status for a in admitted] == [
        "started",
        "started",
        "started",
        "saturated",
        "saturated",
    ]
    status = routine_rate_limit.check(database, now=NOW + 10)
    assert status.runs_last_hour == 3
    assert status.max_runs_per_hour == 3
    assert not status.allowed
    assert status.resets_at == NOW + routine_rate_limit.WINDOW_SECONDS

    dry = routine_dispatch.enqueue(
        agent,
        database,
        _saved_routine(database, "r-dry"),
        NOW + 15,
        routine_dispatch.EnqueueOptions(dry_run=True),
    )
    assert dry.status == "started"

    later = NOW + routine_rate_limit.WINDOW_SECONDS + 0.5
    status_later = routine_rate_limit.check(database, now=later)
    assert status_later.allowed
    assert status_later.runs_last_hour == 2

    recovered = routine_dispatch.enqueue(
        agent, database, _saved_routine(database, "r-after"), later
    )
    assert recovered.status == "started"


def test_routine_dispatch_tick_enforces_hourly_cap_across_due_burst(
    database: sqlite3.Connection, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(routine_rate_limit.ENV_MAX_RUNS_PER_HOUR, "2")
    agent = _agent(database, fake_openai)
    for i in range(5):
        _saved_routine(database, f"burst-{i}", next_at=NOW - (5 - i))

    routine_dispatch.tick(agent, database, NOW)

    status = routine_rate_limit.check(database, now=NOW)
    assert status.runs_last_hour == 2
    assert not status.allowed
    routine_dispatch.tick(agent, database, NOW + 5)
    assert routine_rate_limit.check(database, now=NOW + 5).runs_last_hour == 2
