"""Backend overload resilience: reserved interactive chat slots, saturation retry within the
catch-up window, load-aware background throttling, and wider jittered routine retry backoff."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal

import pytest

from atlas import host_load, paths
from atlas.api.task_recovery import is_held
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import run_admission
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.store import execution_cards, missed_runs, routine_recovery, routines, tasks
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI

TWO_PM = datetime(2026, 11, 2, 14, 0, tzinfo=UTC).timestamp()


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


def _seed_task(
    database: sqlite3.Connection,
    agent: Agent,
    session_id: str,
    *,
    trigger: Literal["chat", "compose", "job"],
    status: str,
    now: float = TWO_PM,
) -> tasks.Task:
    toolset = "chat" if trigger in ("chat", "compose") else "proactive"
    agent.admit(session_id, f"Work for {session_id}", trigger=trigger, toolset=toolset)
    task = tasks.current(database, session_id)
    assert task is not None
    if status == "running":
        database.execute(
            "UPDATE tasks SET status='running',owner='engine',lease_until=? WHERE id=?",
            (now + 3600, task.id),
        )
    elif status == "ready":
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?",
            (task.id,),
        )
    database.commit()
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def _two_pm_routine(
    database: sqlite3.Connection, *, max_delay_seconds: int = 3600
) -> routines.Routine:
    return routines.save(
        database,
        routine_id="afternoon",
        name="Afternoon check",
        instruction="Check open deals",
        schedule="0 14 * * *",
        timezone="UTC",
        enabled=True,
        next_at=TWO_PM,
        max_delay_seconds=max_delay_seconds,
        now=TWO_PM - 3600,
        trigger_json='{"kind": "schedule", "cron": "0 14 * * *", "timezone": "UTC"}',
        timing=routines.EXACT,
    )


def test_reserved_interactive_lane_keeps_chat_running_when_background_fills_its_share(
    database: sqlite3.Connection, agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 4\n")
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")
    _seed_task(database, agent, "bg1", trigger="job", status="running")
    _seed_task(database, agent, "bg2", trigger="job", status="running")
    waiting_bg = _seed_task(database, agent, "bg3", trigger="job", status="ready")
    waiting_chat = _seed_task(database, agent, "chat1", trigger="chat", status="ready")
    waiting_compose = _seed_task(database, agent, "compose1", trigger="compose", status="ready")

    assert is_held(agent, database, waiting_bg, TWO_PM) is True
    assert is_held(agent, database, waiting_chat, TWO_PM) is False
    assert is_held(agent, database, waiting_compose, TWO_PM) is False
    assert run_admission.not_started(database, waiting_bg, now=TWO_PM, resumed=False) == "queued"
    assert run_admission.not_started(database, waiting_chat, now=TWO_PM, resumed=False) is None


def test_saturated_routine_waits_inside_catch_up_window_and_runs_once_queue_drains(
    database: sqlite3.Connection, agent: Agent
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 4\n  queued_tasks: 1\n")
    routine = _two_pm_routine(database, max_delay_seconds=3600)
    blocker = _seed_task(database, agent, "busy", trigger="job", status="ready")

    # At 2:00 PM queue is saturated: leave next_at due, do not skip or post a missed-run card.
    scheduler.tick(agent, database, TWO_PM)
    after_full = routines.find(database, routine.id)
    assert after_full is not None and after_full.next_at == TWO_PM
    assert routines.runs(database, routine.id) == []
    assert execution_cards.list_cards(database) == []

    # At 2:01 PM queue frees up: the 2:00 PM routine now starts automatically.
    claimed = tasks.claim(database, blocker.id, "engine", now=TWO_PM + 40)
    assert claimed is not None
    tasks.finish(database, claimed, "completed", now=TWO_PM + 50)
    scheduler.tick(agent, database, TWO_PM + 60)
    after_free = routines.find(database, routine.id)
    assert after_free is not None and after_free.next_at == TWO_PM + 24 * 3600
    runs = routines.runs(database, routine.id)
    assert len(runs) == 1
    card = execution_cards.find(database, runs[0].id)
    assert card is not None and card.title == "Afternoon check"
    assert execution_cards.list_cards(database) == []


def test_saturated_routine_past_catch_up_window_reports_full_and_advances(
    database: sqlite3.Connection, agent: Agent
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 4\n  queued_tasks: 1\n")
    routine = _two_pm_routine(database, max_delay_seconds=3600)
    _seed_task(database, agent, "busy", trigger="job", status="ready")

    scheduler.tick(agent, database, TWO_PM)
    scheduler.tick(agent, database, TWO_PM + 3601)

    after_late = routines.find(database, routine.id)
    assert after_late is not None and after_late.next_at == TWO_PM + 24 * 3600
    cards = execution_cards.list_cards(database)
    assert len(cards) == 1
    assert missed_runs.FULL in (cards[0].communication or "")


def test_host_load_pressure_throttles_background_without_blocking_chats(
    database: sqlite3.Connection, agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 8\n")
    assert host_load.classify(load_ratio=0.6, avail_mem_ratio=0.4, loop_lag=0.01) == "normal"
    assert host_load.classify(load_ratio=1.5, avail_mem_ratio=0.4, loop_lag=0.01) == "elevated"
    assert host_load.classify(load_ratio=2.2, avail_mem_ratio=0.4, loop_lag=0.01) == "high"
    assert host_load.classify(load_ratio=0.2, avail_mem_ratio=0.06, loop_lag=0.01) == "high"
    assert host_load.classify(load_ratio=0.2, avail_mem_ratio=0.5, loop_lag=0.8) == "high"

    assert host_load.background_slots(8, pressure="normal") == 6
    assert host_load.background_slots(8, pressure="elevated") == 3
    assert host_load.background_slots(8, pressure="high") == 1
    assert host_load.background_slots(1, pressure="high") == 1

    # Under high load, if a chat is running, a new background task waits while a 2nd chat runs.
    monkeypatch.setattr(host_load, "current_pressure", lambda: "high")
    _seed_task(database, agent, "chat1", trigger="chat", status="running")
    waiting_bg = _seed_task(database, agent, "bg1", trigger="job", status="ready")
    waiting_chat = _seed_task(database, agent, "chat2", trigger="chat", status="ready")

    assert is_held(agent, database, waiting_bg, TWO_PM) is True
    assert is_held(agent, database, waiting_chat, TWO_PM) is False


def test_routine_retry_backoff_uses_three_wider_jittered_delays() -> None:
    assert routine_recovery.MOST_RETRIES == 3
    assert routine_recovery.RETRY_DELAYS == (15.0, 60.0, 180.0)
    for attempt, base in enumerate(routine_recovery.RETRY_DELAYS, start=1):
        delays = [routine_recovery.retry_delay(f"task-{i}", attempt) for i in range(12)]
        assert all(base * 0.85 <= delay <= base * 1.15 for delay in delays)
        assert len(set(delays)) > 1
        assert routine_recovery.retry_delay("task-0", attempt) == delays[0]
