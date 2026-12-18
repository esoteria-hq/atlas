"""Tests for routine resilience RPC handlers and contract registration."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from atlas.api import routine_resilience as api_resilience
from atlas.api.contracts.routine_resilience import (
    PreflightRequest,
    RoutineResilienceStatusParams,
    RoutineSelfDeleteParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.proactive.routine_resilience import (
    AUTO_PAUSE_NOTICE,
    SourceOutcomeEvent,
    record_source_outcome,
)
from atlas.store import connections, routines
from atlas.store.db import connect

NOW = datetime(2026, 12, 17, 14, 0, tzinfo=UTC).timestamp()


@dataclass
class _FakeAccounts:
    now: float

    def clock(self) -> datetime:
        return datetime.fromtimestamp(self.now, UTC)


@dataclass
class _FakeConnection:
    database: sqlite3.Connection
    accounts: _FakeAccounts


@pytest.fixture
def connection() -> Iterator[_FakeConnection]:
    with closing(connect()) as db:
        yield _FakeConnection(database=db, accounts=_FakeAccounts(now=NOW))


def test_routine_resilience_answers_registers_three_expected_methods() -> None:
    names = {answer.method.name for answer in api_resilience.ROUTINE_RESILIENCE_ANSWERS}
    assert names == {
        "routine.preflight",
        "routine.resilience_status",
        "routine.self_delete",
    }


def test_rpc_preflight_reports_missing_and_ready_states(
    connection: _FakeConnection,
) -> None:
    missing = asyncio.run(
        api_resilience.preflight(
            connection,
            PreflightRequest(
                instruction="Check Slack and Apple Notes every morning.",
                declared_sources=["slack", "device.note"],
                local_mac_connected=False,
            ),
        )
    )
    assert not missing.ready
    assert missing.missing_connectors == ["slack"]
    assert missing.needs_local_device
    assert {blocker.kind for blocker in missing.blockers} == {
        "missing_connector",
        "local_device_offline",
    }

    connections.save_connection(
        connection.database,
        provider="slack",
        address="alex@example.com",
        name="Slack",
        scopes=("channels:read",),
        now=NOW,
    )

    ready = asyncio.run(
        api_resilience.preflight(
            connection,
            PreflightRequest(
                instruction="Check Slack and Apple Notes every morning.",
                declared_sources=["slack", "device.note"],
                local_mac_connected=True,
            ),
        )
    )
    assert ready.ready
    assert ready.missing_connectors == []
    assert ready.blockers == []


def test_rpc_resilience_status_returns_per_source_health_and_auto_pause(
    connection: _FakeConnection,
) -> None:
    routines.save(
        connection.database,
        routine_id="r-status",
        name="Multi-source watch",
        instruction="Check Slack and site",
        schedule="0 * * * *",
        timezone="UTC",
        enabled=True,
        next_at=NOW + 3600.0,
        now=NOW - 600.0,
        trigger_json='{"kind":"schedule","cron":"0 * * * *","timezone":null}',
    )
    record_source_outcome(
        connection.database,
        "r-status",
        "slack",
        SourceOutcomeEvent(outcome="ok", now=NOW - 30.0),
    )
    for step in range(5):
        record_source_outcome(
            connection.database,
            "r-status",
            "https://blocked.example.com",
            SourceOutcomeEvent(outcome="blocked", now=NOW - 10.0 + step, error="403 bot wall"),
        )
    record_source_outcome(
        connection.database,
        "r-status",
        "linear",
        SourceOutcomeEvent(outcome="auth_failed", now=NOW - 5.0, error="OAuth revoked"),
    )

    result = asyncio.run(
        api_resilience.resilience_status(
            connection,
            RoutineResilienceStatusParams(routine_id="r-status"),
        )
    )
    assert result.routine_id == "r-status"
    assert result.auto_pause_recommended
    assert result.pause_notice == AUTO_PAUSE_NOTICE
    assert result.needs_reconnect
    assert result.active_sources == ["slack"]
    assert set(result.isolated_sources) == {"https://blocked.example.com", "linear"}
    by_source = {item.source_key: item for item in result.sources}
    assert by_source["slack"].status == "healthy"
    assert by_source["https://blocked.example.com"].status == "paused_recommended"
    assert by_source["linear"].status == "needs_reconnect"


def test_rpc_self_delete_retires_routine_and_rejects_unknown_id(
    connection: _FakeConnection,
) -> None:
    routines.save(
        connection.database,
        routine_id="r-temp",
        name="Shipment watch",
        instruction="Watch tracking number until delivered",
        schedule="0 * * * *",
        timezone="UTC",
        enabled=True,
        next_at=NOW + 1800.0,
        now=NOW - 300.0,
        trigger_json='{"kind":"schedule","cron":"0 * * * *","timezone":null}',
    )

    deleted = asyncio.run(
        api_resilience.self_delete(
            connection,
            RoutineSelfDeleteParams(routine_id="r-temp", reason="Tracking marked delivered"),
        )
    )
    assert deleted.deleted
    assert not deleted.already_deleted
    assert deleted.reason == "Tracking marked delivered"

    with pytest.raises(RpcError) as status_error:
        asyncio.run(
            api_resilience.resilience_status(
                connection,
                RoutineResilienceStatusParams(routine_id="r-temp"),
            )
        )
    assert status_error.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as missing_error:
        asyncio.run(
            api_resilience.self_delete(
                connection,
                RoutineSelfDeleteParams(routine_id="does-not-exist"),
            )
        )
    assert missing_error.value.code == RpcErrorCode.INVALID_PARAMS
