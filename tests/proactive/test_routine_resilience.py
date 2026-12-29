"""Tests for Routine Resilience Pack: pre-flight, backoff, isolation, dedupe, dead-man, cursors."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.proactive.routine_resilience import (
    AUTH_NOTICE_COOLDOWN_SECONDS,
    AUTO_PAUSE_NOTICE,
    SourceOutcomeEvent,
    WatchCursorPage,
    advance_watch_cursor,
    backoff_seconds,
    find_dead_man_stale,
    get_watch_cursor,
    healthy_sources,
    list_source_health,
    preflight_check,
    record_source_outcome,
    self_delete_routine,
)
from atlas.store import connections, routines, sessions, tasks
from atlas.store.db import connect

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC).timestamp()


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _save_routine(
    database: sqlite3.Connection,
    routine_id: str,
    *,
    created_at: float = NOW,
    enabled: bool = True,
    schedule: str | None = "0 9 * * *",
    next_at: float | None = NOW + 3600,
    trigger_json: str = '{"kind":"schedule","cron":"0 9 * * *","timezone":null}',
) -> routines.Routine:
    return routines.save(
        database,
        routine_id=routine_id,
        name=f"Routine {routine_id}",
        instruction="Check updates",
        schedule=schedule,
        timezone="UTC",
        enabled=enabled,
        next_at=next_at,
        now=created_at,
        trigger_json=trigger_json,
    )


def test_preflight_flags_missing_connectors_and_passes_when_connected(
    database: sqlite3.Connection,
) -> None:
    report = preflight_check(
        database,
        "Every weekday at 9am, summarize Slack messages and open Linear issues.",
        declared_sources=("linear.issue",),
    )
    assert not report.ready
    assert set(report.missing_connectors) == {"slack", "linear"}
    assert not report.needs_local_device
    assert {issue.kind for issue in report.issues} == {"missing_connector"}

    connections.save_connection(
        database,
        provider="slack",
        address="user@example.com",
        name="Slack",
        scopes=("channels:read",),
        now=NOW,
    )
    connections.save_connection(
        database,
        provider="linear",
        address="user@example.com",
        name="Linear",
        scopes=("read",),
        now=NOW,
    )

    ready_report = preflight_check(
        database,
        "Every weekday at 9am, summarize Slack messages and open Linear issues.",
        declared_sources=("linear.issue",),
    )
    assert ready_report.ready
    assert ready_report.missing_connectors == ()
    assert ready_report.issues == ()
    assert ready_report.warnings == ()


def test_preflight_detects_local_mac_offline_and_reconnect_required(
    database: sqlite3.Connection,
) -> None:
    conn = connections.save_connection(
        database,
        provider="github",
        address="dev@example.com",
        name="GitHub",
        scopes=("repo",),
        now=NOW,
    )
    database.execute("UPDATE connections SET state='needs_reconnect' WHERE id=?", (conn.id,))

    offline_report = preflight_check(
        database,
        "Check Apple Notes and GitHub pull requests every morning.",
        declared_sources=("device.note", "github"),
        local_mac_connected=False,
    )
    assert not offline_report.ready
    assert offline_report.needs_local_device
    assert offline_report.missing_connectors == ("github",)
    kinds = {issue.kind for issue in offline_report.issues}
    assert kinds == {"reconnect_required", "local_device_offline"}

    online_local_only = preflight_check(
        database,
        "Scan Apple Notes for action items.",
        declared_sources=("device.note",),
        local_mac_connected=True,
    )
    assert online_local_only.ready
    assert online_local_only.needs_local_device


def test_transient_429_and_5xx_exponential_backoff_without_breaking_routine(
    database: sqlite3.Connection,
) -> None:
    _save_routine(database, "r-transient")
    expected_delays = [60.0, 120.0, 240.0, 480.0, 960.0, 1920.0, 3600.0, 3600.0]

    for index, delay in enumerate(expected_delays, start=1):
        status_code = 429 if index % 2 == 1 else 503
        result = record_source_outcome(
            database,
            "r-transient",
            "api.example.com",
            SourceOutcomeEvent(
                outcome="transient",
                now=NOW,
                status_code=status_code,
                error=f"HTTP {status_code}",
            ),
        )
        assert result.status == "backoff"
        assert result.consecutive_transient == index
        assert result.backoff_until == NOW + delay
        assert not result.auto_pause_recommended
        assert not result.needs_reconnect
        assert backoff_seconds(index) == delay

    recovered = record_source_outcome(
        database,
        "r-transient",
        "api.example.com",
        SourceOutcomeEvent(outcome="ok", now=NOW + 4000.0),
    )
    assert recovered.status == "healthy"
    assert recovered.consecutive_transient == 0
    assert recovered.backoff_until is None


def test_five_consecutive_blocks_triggers_auto_pause_and_resume_notice(
    database: sqlite3.Connection,
) -> None:
    _save_routine(database, "r-blocks")

    for attempt in range(1, 5):
        step = record_source_outcome(
            database,
            "r-blocks",
            "https://shop.example.com",
            SourceOutcomeEvent(outcome="blocked", now=NOW + attempt, error="Cloudflare challenge"),
        )
        assert step.status == "backoff"
        assert step.consecutive_blocks == attempt
        assert not step.auto_pause_recommended
        assert step.pause_notice is None

    fifth = record_source_outcome(
        database,
        "r-blocks",
        "https://shop.example.com",
        SourceOutcomeEvent(outcome="blocked", now=NOW + 5, error="Cloudflare challenge"),
    )
    assert fifth.status == "paused_recommended"
    assert fifth.consecutive_blocks == 5
    assert fifth.auto_pause_recommended
    assert fifth.pause_notice == AUTO_PAUSE_NOTICE

    ok = record_source_outcome(
        database,
        "r-blocks",
        "https://shop.example.com",
        SourceOutcomeEvent(outcome="ok", now=NOW + 100),
    )
    assert ok.status == "healthy"
    assert ok.consecutive_blocks == 0
    assert not ok.auto_pause_recommended


def test_per_source_fault_isolation_keeps_healthy_sources_running(
    database: sqlite3.Connection,
) -> None:
    _save_routine(database, "r-multi")
    record_source_outcome(
        database,
        "r-multi",
        "slack",
        SourceOutcomeEvent(outcome="ok", now=NOW),
    )
    record_source_outcome(
        database,
        "r-multi",
        "linear",
        SourceOutcomeEvent(outcome="transient", now=NOW, status_code=429, error="Rate limited"),
    )
    record_source_outcome(
        database,
        "r-multi",
        "hubspot",
        SourceOutcomeEvent(outcome="auth_failed", now=NOW, error="Token expired"),
    )

    active, isolated = healthy_sources(
        database,
        "r-multi",
        ["slack", "linear", "hubspot", "notion"],
        now=NOW + 10.0,
    )
    assert active == ["slack", "notion"]
    assert isolated == ["linear", "hubspot"]

    # After linear's 60s transient backoff expires, linear returns to active;
    # hubspot stays isolated until reconnected.
    active_later, isolated_later = healthy_sources(
        database,
        "r-multi",
        ["slack", "linear", "hubspot", "notion"],
        now=NOW + 61.0,
    )
    assert active_later == ["slack", "linear", "notion"]
    assert isolated_later == ["hubspot"]


def test_auth_reconnect_notifications_deduplicated_once_per_day(
    database: sqlite3.Connection,
) -> None:
    _save_routine(database, "r-auth")

    first = record_source_outcome(
        database,
        "r-auth",
        "google",
        SourceOutcomeEvent(outcome="auth_failed", now=NOW, error="invalid_grant"),
    )
    assert first.status == "needs_reconnect"
    assert first.needs_reconnect
    assert first.should_notify_reconnect

    second = record_source_outcome(
        database,
        "r-auth",
        "google",
        SourceOutcomeEvent(outcome="auth_failed", now=NOW + 3600.0, error="invalid_grant"),
    )
    assert second.needs_reconnect
    assert not second.should_notify_reconnect

    next_day = record_source_outcome(
        database,
        "r-auth",
        "google",
        SourceOutcomeEvent(
            outcome="auth_failed",
            now=NOW + AUTH_NOTICE_COOLDOWN_SECONDS,
            error="invalid_grant",
        ),
    )
    assert next_day.needs_reconnect
    assert next_day.should_notify_reconnect


def test_dead_man_stale_detects_24h_zero_runs_and_unfinished_setup(
    database: sqlite3.Connection,
) -> None:
    day_ago = NOW - 86400.0 - 60.0
    _save_routine(database, "r-stale-zero", created_at=day_ago)
    _save_routine(
        database,
        "r-stale-unfinished",
        created_at=day_ago - 10.0,
        schedule=None,
        next_at=None,
        trigger_json="{}",
    )
    _save_routine(database, "r-fresh", created_at=NOW - 3600.0)
    _save_routine(database, "r-disabled", created_at=day_ago, enabled=False)
    _save_routine(database, "brief:morning", created_at=day_ago)

    ran_routine = _save_routine(database, "r-has-run", created_at=day_ago)
    sessions.create_session(
        database,
        "s-1",
        source="job",
        model="gpt-6-luna",
        now=day_ago + 300.0,
    )
    message_id = sessions.add_message(
        database,
        "s-1",
        sessions.Message(role="user", content="Check updates"),
        now=day_ago + 300.0,
    )
    task = tasks.begin(
        database,
        session_id="s-1",
        message_id=message_id,
        instruction="Check updates",
        trigger="job",
        toolset="routine",
        owner="worker-1",
        now=day_ago + 300.0,
    )
    database.execute(
        "INSERT INTO routine_runs (routine_id, task_id, scheduled_at, occurrence, skip_reason) "
        "VALUES (?, ?, ?, ?, NULL)",
        (ran_routine.id, task.id, day_ago + 300.0, "scheduled:1"),
    )

    stale = find_dead_man_stale(database, now=NOW)
    by_id = {item.routine_id: item for item in stale}
    assert set(by_id) == {"r-stale-zero", "r-stale-unfinished"}
    assert by_id["r-stale-zero"].reason == "zero_runs"
    assert by_id["r-stale-unfinished"].reason == "unfinished_setup"
    assert "24 hours" in by_id["r-stale-zero"].explanation


def test_paginated_watch_cursors_persist_across_bursts(database: sqlite3.Connection) -> None:
    _save_routine(database, "r-watch")
    assert get_watch_cursor(database, "r-watch", "gmail:inbox") is None

    first = advance_watch_cursor(
        database,
        "r-watch",
        "gmail:inbox",
        WatchCursorPage(cursor="cursor-page-2", page_count=3, now=NOW),
    )
    assert first.cursor == "cursor-page-2"
    assert first.last_page_count == 3

    second = advance_watch_cursor(
        database,
        "r-watch",
        "gmail:inbox",
        WatchCursorPage(cursor="cursor-page-5", page_count=4, now=NOW + 30.0),
    )
    loaded = get_watch_cursor(database, "r-watch", "gmail:inbox")
    assert loaded == second
    assert loaded is not None
    assert loaded.cursor == "cursor-page-5"
    assert loaded.last_page_count == 4


def test_self_delete_routine_cleanly_retires_and_clears_state(
    database: sqlite3.Connection,
) -> None:
    _save_routine(database, "r-ephemeral")
    record_source_outcome(
        database,
        "r-ephemeral",
        "web:prices",
        SourceOutcomeEvent(outcome="transient", now=NOW, status_code=503),
    )
    advance_watch_cursor(
        database,
        "r-ephemeral",
        "web:prices",
        WatchCursorPage(cursor="c-9", page_count=2, now=NOW),
    )

    outcome = self_delete_routine(
        database,
        "r-ephemeral",
        reason="Package delivered, watch complete.",
        now=NOW + 120.0,
    )
    assert outcome.deleted
    assert not outcome.already_deleted

    found = routines.find(database, "r-ephemeral")
    assert found is not None
    assert found.deleted
    assert not found.enabled
    assert found.next_at is None
    assert found.stop_reason == "watch_finished"
    assert found.stop_note == "Package delivered, watch complete."
    assert list_source_health(database, "r-ephemeral", now=NOW + 120.0) == []
    assert get_watch_cursor(database, "r-ephemeral", "web:prices") is None

    second = self_delete_routine(
        database,
        "r-ephemeral",
        reason="Repeated call",
        now=NOW + 200.0,
    )
    assert not second.deleted
    assert second.already_deleted


def test_transient_outcome_after_auto_pause_threshold_matches_persisted_health(
    database: sqlite3.Connection,
) -> None:
    _save_routine(database, "r-blocked-then-transient")
    for attempt in range(1, 6):
        record_source_outcome(
            database,
            "r-blocked-then-transient",
            "https://shop.example.com",
            SourceOutcomeEvent(outcome="blocked", now=NOW + attempt, error="Cloudflare challenge"),
        )

    at = NOW + 10.0
    result = record_source_outcome(
        database,
        "r-blocked-then-transient",
        "https://shop.example.com",
        SourceOutcomeEvent(outcome="transient", now=at, status_code=503, error="HTTP 503"),
    )
    [persisted] = list_source_health(database, "r-blocked-then-transient", now=at)

    assert result.status == persisted.status == "paused_recommended"
    assert result.auto_pause_recommended
    assert result.pause_notice == AUTO_PAUSE_NOTICE
    assert persisted.isolated_reason == "auto_paused_blocked"

    recovered = record_source_outcome(
        database,
        "r-blocked-then-transient",
        "https://shop.example.com",
        SourceOutcomeEvent(outcome="ok", now=at + 10.0),
    )
    [after_ok] = list_source_health(database, "r-blocked-then-transient", now=at + 10.0)
    assert recovered.status == after_ok.status == "healthy"
