"""Battery DarkWake power gating for automatic background tasks and proactive jobs."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest

from atlas import host_load, host_power
from atlas.api.task_recovery import is_held
from atlas.config import Efforts, LanguageModelConfig
from atlas.connections.reach import Using
from atlas.harness import run_admission
from atlas.harness.agent import Agent
from atlas.host_power import PowerState, should_defer_for_power
from atlas.integrations.providers import Providers
from atlas.proactive.jobs import Counts, JobKind
from atlas.proactive.worker import Worker
from atlas.store import tasks
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

TWO_PM = datetime(2026, 12, 24, 14, 0, tzinfo=UTC).timestamp()


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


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
        clock=lambda: datetime.fromtimestamp(TWO_PM, UTC),
    )


def _seed_ready_task(
    database: sqlite3.Connection,
    agent: Agent,
    session_id: str,
    *,
    trigger: Literal["chat", "job"],
    parent_id: str | None = None,
) -> tasks.Task:
    toolset = "chat" if trigger == "chat" else ("child" if parent_id else "tidy_up")
    agent.admit(session_id, f"Work for {session_id}", trigger=trigger, toolset=toolset)
    task = tasks.current(database, session_id)
    assert task is not None
    database.execute(
        "UPDATE tasks SET status='ready', owner=NULL, lease_until=0, parent_id=? WHERE id=?",
        (parent_id, task.id),
    )
    database.commit()
    found = tasks.find(database, task.id)
    assert found is not None
    return found


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (PowerState(on_battery=True, user_full_wake=False, clamshell_closed=True), True),
        (PowerState(on_battery=True, user_full_wake=False, clamshell_closed=False), True),
        (PowerState(on_battery=True, user_full_wake=True, clamshell_closed=True), True),
        (PowerState(on_battery=True, user_full_wake=True, clamshell_closed=False), False),
        (PowerState(on_battery=False, user_full_wake=False, clamshell_closed=True), False),
        (PowerState(on_battery=False, user_full_wake=True, clamshell_closed=False), False),
        (PowerState(on_battery=None, user_full_wake=None, clamshell_closed=None), False),
    ],
)
def test_should_defer_for_power_truth_table(state: PowerState, expected: bool) -> None:
    assert should_defer_for_power(state) is expected


def test_power_paused_caches_and_refreshes_on_transition(monkeypatch: pytest.MonkeyPatch) -> None:
    host_power.reset_cache()
    samples = iter(
        [
            PowerState(on_battery=True, user_full_wake=True, clamshell_closed=False),
            PowerState(on_battery=True, user_full_wake=False, clamshell_closed=True),
            PowerState(on_battery=False, user_full_wake=False, clamshell_closed=True),
        ]
    )
    reads = 0

    def fake_read() -> PowerState:
        nonlocal reads
        reads += 1
        return next(samples)

    monkeypatch.setattr(host_power, "read_power_state", fake_read)
    try:
        assert host_power.power_paused(now=100.0) is False
        assert host_power.power_paused(now=101.0) is False
        assert reads == 1

        assert host_power.power_paused(now=103.0) is True
        assert reads == 2

        assert host_power.power_paused(now=106.0) is False
        assert reads == 3
    finally:
        host_power.reset_cache()


def test_power_paused_settles_after_system_sleep_jump_even_on_ac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host_power.reset_cache()
    ac_awake = PowerState(on_battery=False, user_full_wake=True, clamshell_closed=False)
    monkeypatch.setattr(host_power, "read_power_state", lambda: ac_awake)
    try:
        assert host_power.power_paused(now=100.0, wall_now=1_000.0) is False
        assert host_power.power_paused(now=100.5, wall_now=1_000.5 + 3600.0) is True
        assert (
            host_power.power_paused(
                now=100.5 + host_power.WAKE_SETTLE_SECONDS - 1.0,
                wall_now=1_000.5 + 3600.0 + host_power.WAKE_SETTLE_SECONDS - 1.0,
            )
            is True
        )
        assert (
            host_power.power_paused(
                now=100.5 + host_power.WAKE_SETTLE_SECONDS + 1.0,
                wall_now=1_000.5 + 3600.0 + host_power.WAKE_SETTLE_SECONDS + 1.0,
            )
            is False
        )
    finally:
        host_power.reset_cache()


def test_power_paused_settles_after_darkwake_to_full_wake_transition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host_power.reset_cache()
    samples = iter(
        [
            PowerState(on_battery=True, user_full_wake=False, clamshell_closed=True),
            PowerState(on_battery=True, user_full_wake=True, clamshell_closed=False),
            PowerState(on_battery=True, user_full_wake=True, clamshell_closed=False),
            PowerState(on_battery=True, user_full_wake=True, clamshell_closed=False),
        ]
    )
    monkeypatch.setattr(host_power, "read_power_state", lambda: next(samples))
    try:
        assert host_power.power_paused(now=100.0, wall_now=100.0) is True
        assert host_power.power_paused(now=103.0, wall_now=103.0) is True
        assert (
            host_power.power_paused(
                now=103.0 + host_power.WAKE_SETTLE_SECONDS - 1.0,
                wall_now=103.0 + host_power.WAKE_SETTLE_SECONDS - 1.0,
            )
            is True
        )
        assert (
            host_power.power_paused(
                now=103.0 + host_power.WAKE_SETTLE_SECONDS + 1.0,
                wall_now=103.0 + host_power.WAKE_SETTLE_SECONDS + 1.0,
            )
            is False
        )
    finally:
        host_power.reset_cache()


def test_task_recovery_holds_all_tasks_during_battery_darkwake_but_interactive_admits(
    database: sqlite3.Connection, agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")
    parent = _seed_ready_task(database, agent, "parent-job", trigger="job")
    child = _seed_ready_task(database, agent, "child-job", trigger="job", parent_id=parent.id)
    recovered_chat = _seed_ready_task(database, agent, "chat-recover", trigger="chat")

    monkeypatch.setattr(host_load, "power_paused", lambda: True)
    assert is_held(agent, database, parent, TWO_PM) is True
    assert is_held(agent, database, child, TWO_PM) is True
    assert is_held(agent, database, recovered_chat, TWO_PM) is True
    assert run_admission.not_started(database, recovered_chat, now=TWO_PM, resumed=False) is None

    monkeypatch.setattr(host_load, "power_paused", lambda: False)
    assert is_held(agent, database, parent, TWO_PM) is False
    assert is_held(agent, database, child, TWO_PM) is False
    assert is_held(agent, database, recovered_chat, TWO_PM) is False


@pytest.mark.anyio
async def test_worker_skips_due_jobs_during_battery_darkwake_and_runs_after_wake(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = MovableClock(datetime(2026, 12, 24, 14, 0, tzinfo=UTC))
    ran: list[str] = []

    async def run_job(_: Using) -> Counts:
        ran.append("ran")
        return {"ok": 1}

    kind = JobKind(run_job, longest_run=timedelta(minutes=15), lease=timedelta(minutes=5))
    worker = Worker(database, Providers(), clock, kinds={"memory.upkeep": kind})

    monkeypatch.setattr(host_load, "power_paused", lambda: True)
    await worker.look()
    assert ran == []

    monkeypatch.setattr(host_load, "power_paused", lambda: False)
    await worker.look()
    assert ran == ["ran"]
