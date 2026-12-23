"""Transient network drops in source observers and connection polling log one-line warnings;
unexpected bugs still log errors with tracebacks."""

import asyncio
import json
import logging
import sqlite3
import traceback
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api import brief_delivery, calendar, meeting_notes, routine_filters, source_observers
from atlas.api.contracts.meetings import CalendarListResult, Meeting
from atlas.connections import mail
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.hosted_mcp_catalog import NotesListing
from atlas.integrations.errors import brief_network_error
from atlas.integrations.providers import Providers
from atlas.integrations.public_address import NotPublic
from atlas.store import (
    connections,
    db,
    event_ownership,
    observations,
    routines,
    source_positions,
)
from atlas.store.custom_mcp import SavedMcp
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.waits import until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _observer_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == "atlas.api.source_observers"]


def _traceback_text(record: logging.LogRecord) -> str:
    if record.exc_text:
        return record.exc_text
    if record.exc_info:
        return "".join(traceback.format_exception(*record.exc_info))
    return ""


def _mail_problem(account: str) -> str | None:
    with closing(db.connect()) as database:
        position = source_positions.find(database, account, "mail")
    return position.problem if position else None


def test_transient_network_drop_logs_one_line_warning_and_recovers(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)

    online_handle = fake_google.handle_async_request
    offline = True

    async def maybe_offline(request: httpx.Request) -> httpx.Response:
        if offline:
            raise httpx.ConnectError("All connection attempts failed", request=request)
        return await online_handle(request)

    monkeypatch.setattr(fake_google, "handle_async_request", maybe_offline)
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")
    gmail_tells_atlas(account, clock)

    until(lambda: _mail_problem(account) is not None)
    records = _observer_records(caplog)
    warnings = [r for r in records if r.levelno == logging.WARNING]
    errors = [r for r in records if r.levelno >= logging.ERROR]
    assert warnings, f"expected WARNING log for network drop, got {records}"
    assert errors == [], f"network drop must not log ERROR, got {errors}"
    assert all(not _traceback_text(r) for r in warnings), "network drop warning must omit traceback"
    assert all("\n" not in r.getMessage() for r in warnings)
    assert any("ConnectError" in r.getMessage() for r in warnings)

    offline = False
    fake_openai.reply("Read the new email quietly.")
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "after-drop",
            sender="buyer@customer.com",
            subject="Back online",
            text="Sending the signed contract now.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    assert _mail_problem(account) is None


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout(""),
        httpx.ReadError("peer closed connection"),
        ConnectionResetError("Connection reset by peer"),
    ],
    ids=["read-timeout", "read-error", "connection-reset"],
)
def test_isolated_logs_warning_without_traceback_for_transport_and_connection_errors(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)

    async def fail_read(reach: Any, thread_id: str) -> Any:
        raise failure

    monkeypatch.setattr(mail, "read_thread", fail_read)
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "network-drop",
            sender="buyer@customer.com",
            subject="Pricing",
            text="Checking pricing.",
            received=int(clock().timestamp() * 1000),
        )
    )
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")
    gmail_tells_atlas(account, clock)

    until(lambda: _mail_problem(account) is not None)
    records = _observer_records(caplog)
    warnings = [r for r in records if r.levelno == logging.WARNING]
    errors = [r for r in records if r.levelno >= logging.ERROR]
    assert warnings, f"expected WARNING for {type(failure).__name__}"
    assert errors == [], f"unexpected ERROR for {type(failure).__name__}: {errors}"
    assert all(not _traceback_text(r) for r in warnings)
    assert any(type(failure).__name__ in r.getMessage() for r in warnings)


@pytest.mark.parametrize(
    "bug",
    [
        RuntimeError("unexpected parser bug"),
        KeyError("missing_field"),
        FileNotFoundError("local credential missing"),
        NotPublic("169.254.169.254 is on a private or local network"),
        httpx.LocalProtocolError("Invalid header value"),
        httpx.UnsupportedProtocol("Request URL is missing an 'http://' or 'https://' protocol."),
    ],
    ids=[
        "runtime-error",
        "key-error",
        "local-file-error",
        "not-public",
        "local-protocol-error",
        "unsupported-protocol",
    ],
)
def test_unexpected_observer_bug_still_logs_error_with_traceback(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    bug: Exception,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)

    async def blow_up(reach: Any, thread_id: str) -> Any:
        raise bug

    monkeypatch.setattr(mail, "read_thread", blow_up)
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "bug-thread",
            sender="buyer@customer.com",
            subject="Broken",
            text="Triggers a bug.",
            received=int(clock().timestamp() * 1000),
        )
    )
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")
    gmail_tells_atlas(account, clock)

    until(lambda: _mail_problem(account) is not None)
    records = _observer_records(caplog)
    warnings = [r for r in records if r.levelno == logging.WARNING]
    errors = [r for r in records if r.levelno == logging.ERROR]
    assert warnings == [], f"unexpected WARNING for {type(bug).__name__}: {warnings}"
    assert errors, f"expected ERROR for unexpected {type(bug).__name__}"
    assert any(
        "Traceback" in _traceback_text(r) and type(bug).__name__ in _traceback_text(r)
        for r in errors
    ), "unexpected error must preserve traceback"


def test_collector_network_drop_logs_warning(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)

    async def collector_offline(_reach: Any) -> None:
        raise httpx.ConnectError("DNS lookup failed")

    monkeypatch.setattr(source_observers, "_COLLECTORS", (("google", collector_offline),))
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")

    def collector_problem() -> str | None:
        with closing(db.connect()) as database:
            return source_positions.collector_problem(database, account, "google")

    until(lambda: collector_problem() is not None)
    records = _observer_records(caplog)
    assert any(r.levelno == logging.WARNING and not _traceback_text(r) for r in records)
    assert not any(r.levelno >= logging.ERROR for r in records)


def _slack_account(database: sqlite3.Connection, clock: MovableClock) -> str:
    return connections.save_connection(
        database,
        provider="slack",
        address="sam@acme.com",
        name="Acme",
        scopes=(),
        now=clock().timestamp(),
    ).id


def test_routine_filter_network_drop_logs_warning_while_bug_logs_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = MovableClock(datetime(2026, 10, 10, 12, tzinfo=UTC))
    with closing(db.connect()) as database:
        using, account = Using(database, Providers(), clock), _slack_account(database, clock)
        routines.save(
            database,
            routine_id="r-1",
            name="Check thread",
            instruction="Check it.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=clock().timestamp(),
            trigger_json=json.dumps(
                {
                    "kind": "event",
                    "source": "slack.thread",
                    "connection_id": account,
                    "about": "pricing",
                }
            ),
        )
        observation = observations.Observation(
            "slack.thread", account, "C1:1.0", "1.0", clock().timestamp(), {}
        )
        observations.receive(database, observation, clock().timestamp())
        receipt = observations.receipt_id(database, observation)
        assert receipt is not None
        assert [
            owner.routine_id for owner in event_ownership.awaiting_filters(database, receipt)
        ] == ["r-1"]

        async def net_fail(_using: Using, _obs: observations.Observation) -> None:
            raise httpx.ConnectError("All connection attempts failed")

        monkeypatch.setattr(routine_filters, "_read", net_fail)
        caplog.set_level(logging.WARNING, logger="atlas.api.routine_filters")
        asyncio.run(routine_filters.check(using, None, [observation]))

        filter_records = [r for r in caplog.records if r.name == "atlas.api.routine_filters"]
        assert any(
            r.levelno == logging.WARNING
            and not _traceback_text(r)
            and "couldn't reach the network" in r.getMessage()
            for r in filter_records
        )
        assert not any(r.levelno >= logging.ERROR for r in filter_records)
        assert event_ownership.awaiting_filters(database, receipt) == []
        assert [owner.routine_id for owner in event_ownership.owners(database, receipt)] == ["r-1"]

        caplog.clear()
        observation_bug = observations.Observation(
            "slack.thread", account, "C1:2.0", "2.0", clock().timestamp(), {}
        )
        observations.receive(database, observation_bug, clock().timestamp())
        bug_receipt = observations.receipt_id(database, observation_bug)
        assert bug_receipt is not None

        async def code_bug(_using: Using, _obs: observations.Observation) -> None:
            raise KeyError("bad payload")

        monkeypatch.setattr(routine_filters, "_read", code_bug)
        asyncio.run(routine_filters.check(using, None, [observation_bug]))

        bug_records = [r for r in caplog.records if r.name == "atlas.api.routine_filters"]
        assert any(
            r.levelno == logging.ERROR
            and "Traceback" in _traceback_text(r)
            and "KeyError" in _traceback_text(r)
            for r in bug_records
        )
        assert event_ownership.awaiting_filters(database, bug_receipt) == []
        assert [owner.routine_id for owner in event_ownership.owners(database, bug_receipt)] == [
            "r-1"
        ]


def test_routine_filter_timeout_logs_timeout_warning_and_fails_open(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = MovableClock(datetime(2026, 10, 10, 12, tzinfo=UTC))
    with closing(db.connect()) as database:
        using, account = Using(database, Providers(), clock), _slack_account(database, clock)
        routines.save(
            database,
            routine_id="r-1",
            name="Check thread",
            instruction="Check it.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=clock().timestamp(),
            trigger_json=json.dumps(
                {
                    "kind": "event",
                    "source": "slack.thread",
                    "connection_id": account,
                    "about": "pricing",
                }
            ),
        )
        observation = observations.Observation(
            "slack.thread", account, "C1:3.0", "3.0", clock().timestamp(), {}
        )
        observations.receive(database, observation, clock().timestamp())
        receipt = observations.receipt_id(database, observation)
        assert receipt is not None

        async def slow_read(_using: Using, _obs: observations.Observation) -> None:
            raise TimeoutError

        monkeypatch.setattr(routine_filters, "_read", slow_read)
        caplog.set_level(logging.WARNING, logger="atlas.api.routine_filters")
        asyncio.run(routine_filters.check(using, None, [observation]))

        records = [r for r in caplog.records if r.name == "atlas.api.routine_filters"]
        assert any(
            r.levelno == logging.WARNING
            and not _traceback_text(r)
            and "timed out" in r.getMessage()
            and "couldn't reach the network" not in r.getMessage()
            for r in records
        ), [r.getMessage() for r in records]
        assert not any(r.levelno >= logging.ERROR for r in records)
        assert event_ownership.awaiting_filters(database, receipt) == []
        assert [owner.routine_id for owner in event_ownership.owners(database, receipt)] == ["r-1"]


def _notes_app(app_id: str, name: str, url: str, checked_at: float) -> meeting_notes.NotesApp:
    return meeting_notes.NotesApp(
        app_id,
        name,
        NotesListing(tool="list_meetings", arguments={}),
        SavedMcp(app_id, name, url, "oauth", "dynamic", 1, 1, [], checked_at, "connected", None),
    )


def test_brief_delivery_notes_poll_network_drop_logs_warning_while_bug_logs_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    now = datetime(2026, 10, 10, 16, 2, tzinfo=UTC)
    clock = MovableClock(now)
    meeting = Meeting(
        id="m-1",
        title="Acme review",
        start=now - timedelta(minutes=62),
        end=now - timedelta(minutes=2),
        attendees=["buyer@acme.com"],
        accepted=True,
    )
    apps = [
        _notes_app("granola", "Granola", "https://mcp.granola.ai/mcp", now.timestamp()),
        _notes_app("other", "Other Notes", "https://notes.example/mcp", now.timestamp()),
    ]

    def connected_apps(_database: Any) -> list[meeting_notes.NotesApp]:
        return apps

    async def fake_listing(*_args: Any, **_kwargs: Any) -> CalendarListResult:
        return CalendarListResult(
            calendar="connected",
            connection_id=None,
            accounts=[],
            meetings=[meeting],
            incomplete=False,
            calendar_problem=None,
        )

    async def stop_after_one_pass(_seconds: float) -> None:
        raise asyncio.CancelledError

    with closing(db.connect()) as database:
        routines.save(
            database,
            routine_id="brief:post",
            name="Post-meeting",
            instruction="Write it up.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=now.timestamp(),
        )
        polled: list[str] = []

        async def listed_network_drop(
            _db: Any, _providers: Any, app: meeting_notes.NotesApp, *_args: Any
        ) -> dict[str, Any]:
            polled.append(app.name)
            if app.name == "Granola":
                raise httpx.ConnectError("All connection attempts failed")
            return {"meetings": []}

        monkeypatch.setattr(calendar, "listing", fake_listing)
        monkeypatch.setattr(meeting_notes, "connected", connected_apps)
        monkeypatch.setattr(meeting_notes, "listed", listed_network_drop)
        monkeypatch.setattr(brief_delivery.asyncio, "sleep", stop_after_one_pass)
        caplog.set_level(logging.WARNING, logger="atlas.api.brief_delivery")

        with pytest.raises(asyncio.CancelledError):
            asyncio.run(brief_delivery.recover(cast(Agent, None), database, clock, Providers()))

        assert polled == ["Granola", "Other Notes"]
        records = [r for r in caplog.records if r.name == "atlas.api.brief_delivery"]
        assert any(
            r.levelno == logging.WARNING
            and not _traceback_text(r)
            and "Granola" in r.getMessage()
            and "ConnectError" in r.getMessage()
            for r in records
        )
        assert not any(r.levelno >= logging.ERROR for r in records)

        caplog.clear()

        async def listed_bug(*_args: Any) -> dict[str, Any]:
            raise RuntimeError("unexpected schema error")

        monkeypatch.setattr(meeting_notes, "listed", listed_bug)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(brief_delivery.recover(cast(Agent, None), database, clock, Providers()))

        bug_records = [r for r in caplog.records if r.name == "atlas.api.brief_delivery"]
        assert any(
            r.levelno == logging.ERROR
            and "Traceback" in _traceback_text(r)
            and "RuntimeError" in _traceback_text(r)
            for r in bug_records
        )


def test_multiline_and_secret_bearing_network_error_logs_single_redacted_warning(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)

    async def fail_read(reach: Any, thread_id: str) -> Any:
        raise httpx.ConnectError("line one\n  bearer sk-secret12345678901234567890")

    monkeypatch.setattr(mail, "read_thread", fail_read)
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "secret-drop",
            sender="buyer@customer.com",
            subject="Pricing",
            text="Checking pricing.",
            received=int(clock().timestamp() * 1000),
        )
    )
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")
    gmail_tells_atlas(account, clock)

    until(lambda: _mail_problem(account) is not None)
    warnings = [r for r in _observer_records(caplog) if r.levelno == logging.WARNING]
    assert warnings
    assert all("\n" not in r.getMessage() for r in warnings)
    assert all("sk-secret12345678901234567890" not in r.getMessage() for r in warnings)
    assert all(not _traceback_text(r) for r in warnings)


def test_brief_network_error_redacts_query_token_and_code() -> None:
    error = httpx.ConnectError(
        "GET https://example.com/callback?token=mysecrettoken12345&code=4/0AfJohXkqXYZ123abc failed"
    )
    summary = brief_network_error(error)
    assert "mysecrettoken12345" not in summary
    assert "4/0AfJohXkqXYZ123abc" not in summary
    assert "token=[REDACTED]" in summary
    assert "code=[REDACTED]" in summary
