"""Self-hosted proactivity wiring (P0.3): mail.changed routines on polled mail, GitHub webhook
route checks and Mac PR polling continuity, Outlook mail health and custom folders, and waking
calendar offers on polled mail."""

from __future__ import annotations

import asyncio
import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.api import graph_source_health, routine_readiness, source_observers
from atlas.api.contracts.routines import EventTrigger, GitHubTrigger, RoutineSaveParams
from atlas.api.routine_guard import Environment, ExecutionConnection
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.store import (
    coding_jobs,
    db,
    github_events,
    mac_pull_request_reads,
    offers,
    sessions,
    source_positions,
    tasks,
)
from atlas.store import github as github_store
from atlas.store.connections import Connection as Account
from atlas.store.connections import save_connection
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.google_data import Mail

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()


def _now() -> datetime:
    return NOW


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(b"k" * 32).decode())
    with closing(db.connect()) as conn:
        yield conn


def _account(database: sqlite3.Connection, provider: str, scopes: tuple[str, ...]) -> Account:
    return save_connection(
        database,
        provider=provider,
        address="dana@acme.com",
        name="Dana",
        scopes=scopes,
        now=NOW_TS,
    )


def _routine_conn(database: sqlite3.Connection) -> ExecutionConnection:
    return ExecutionConnection(database, cast(Any, None), Environment(_now, None, Providers()))


def _poll_mail(using: Using, reach: Reach) -> None:
    poll = source_observers._mail  # pyright: ignore[reportPrivateUsage] - tests drive one poll step
    asyncio.run(poll(using, reach))


def test_self_hosted_mail_changed_routine_can_be_enabled_for_polled_gmail_and_outlook(
    database: sqlite3.Connection,
) -> None:
    conn = _routine_conn(database)
    gmail = _account(database, "google", tuple(GOOGLE_SCOPES))
    outlook = _account(database, "microsoft", tuple(MICROSOFT_SCOPES))

    for account in (gmail, outlook):
        params = RoutineSaveParams(
            name="Reply watcher",
            instruction="Watch incoming replies.",
            trigger=EventTrigger(kind="event", source="mail.changed", connection_id=account.id),
            enabled=True,
        )
        routine_readiness.check(conn, params)

    source_positions.problem(database, gmail.id, "mail", "quota exceeded", NOW_TS)
    with pytest.raises(ValueError, match="event coverage"):
        routine_readiness.check(
            conn,
            RoutineSaveParams(
                name="Broken mail watcher",
                instruction="Watch incoming replies.",
                trigger=EventTrigger(kind="event", source="mail.changed", connection_id=gmail.id),
                enabled=True,
            ),
        )

    routine_readiness.check(
        conn,
        RoutineSaveParams(
            name="Calendar watcher",
            instruction="Watch calendar changes.",
            trigger=EventTrigger(kind="event", source="google.calendar", connection_id=gmail.id),
            enabled=True,
        ),
    )

    slack = _account(database, "slack", ("channels:history",))
    with pytest.raises(ValueError, match="event coverage"):
        routine_readiness.check(
            conn,
            RoutineSaveParams(
                name="Slack watcher",
                instruction="Watch Slack messages.",
                trigger=EventTrigger(kind="event", source="slack.thread", connection_id=slack.id),
                enabled=True,
            ),
        )


def test_self_hosted_github_routine_requires_webhook_route_and_mac_pr_polling_continues(
    database: sqlite3.Connection,
) -> None:
    conn = _routine_conn(database)
    gh = _account(database, "github", ("repo",))
    github_store.select(database, gh.id, [42])
    params = RoutineSaveParams(
        name="PR watcher",
        instruction="Watch PR comments.",
        trigger=GitHubTrigger(
            kind="github",
            connection_id=gh.id,
            repository_id=42,
            repo="acme/app",
            pr=12,
            events=["pr-comment"],
        ),
        enabled=True,
    )

    with pytest.raises(ValueError, match="event"):
        routine_readiness.check(conn, params)

    github_events.routed(database, gh.id, "r" * 32, ("7",), "octocat", now=NOW_TS)
    routine_readiness.check(conn, params)


def test_self_hosted_mac_pr_polling_continues_without_github_webhook_route(
    database: sqlite3.Connection,
) -> None:
    gh = _account(database, "github", ("repo",))
    github_store.select(database, gh.id, [42])
    sessions.create_session(database, "sess-1", source="chat", model="test", now=NOW_TS)
    message_id = sessions.add_message(
        database,
        "sess-1",
        sessions.Message(role="user", content="fix bug"),
        now=NOW_TS,
    )
    task = tasks.begin(
        database,
        session_id="sess-1",
        message_id=message_id,
        instruction="fix bug",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=NOW_TS,
    )
    coding_jobs.started(
        database,
        coding_jobs.Job(
            job_id="job-1",
            task_id=task.id,
            agent="codex",
            place="mac",
            repo="acme/app",
            title="fix bug",
            work_branch="fix",
            started_at=NOW_TS,
            result=None,
            device_id="dev-1",
        ),
        give_up_at=NOW_TS + 3600,
    )
    pr_url = "https://github.com/acme/app/pull/12"
    coding_jobs.observed(
        database,
        "job-1",
        coding_jobs.Result(state="done", summary="done", pr_url=pr_url),
        now=NOW_TS,
    )
    coding_jobs.pr_checked(database, "job-1", pr_url)
    database.execute(
        "INSERT INTO coding_job_repositories "
        "(job_id, task_id, connection_id, repository_id, full_name, base_branch, "
        "draft, made_at, pr_number) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-1", task.id, gh.id, 42, "acme/app", "main", 0, NOW_TS, 12),
    )
    database.commit()

    due_without_route = mac_pull_request_reads.due(database, now=NOW_TS, every=180.0)
    assert [item.job_id for item in due_without_route] == ["job-1"]

    github_events.routed(database, gh.id, "r" * 32, ("7",), "octocat", now=NOW_TS)
    assert mac_pull_request_reads.due(database, now=NOW_TS, every=180.0) == []


def test_self_hosted_outlook_surfaces_mail_problem_without_bindings(
    database: sqlite3.Connection,
) -> None:
    outlook = _account(database, "microsoft", tuple(MICROSOFT_SCOPES))
    source_positions.problem(database, outlook.id, "mail", "Graph returned 503", NOW_TS)

    health = graph_source_health.describe(database, outlook, "Outlook", NOW_TS)
    assert health is not None
    assert health.state == "interrupted"
    assert "Graph returned 503" in health.reason


def test_self_hosted_outlook_polls_custom_mail_folders(
    database: sqlite3.Connection,
) -> None:
    outlook = _account(database, "microsoft", tuple(MICROSOFT_SCOPES))
    fake = FakeMicrosoft()
    save_tokens(outlook.id, fake.signed_in("dana@acme.com"))
    using = Using(database, Providers(fake.provider()), _now)
    reach = reach_by_id(using, outlook.id)
    assert reach is not None

    for _ in range(10):
        _poll_mail(using, reach)
        position = source_positions.find(database, outlook.id, "mail")
        if position is not None and position.cursor is None:
            break

    fake.mailbox("dana@acme.com").add(
        OutlookMail(
            message_id="msg-client-1",
            conversation_id="conv-client-1",
            sender="priya@client.example",
            subject="Renewal signed",
            text="We signed the $48,000 renewal.",
            to=["dana@acme.com"],
            received="2026-12-08T12:01:00Z",
            folder="clients-folder",
        )
    )
    database.execute(
        "UPDATE source_positions SET next_at=? WHERE connection_id=? AND product='mail'",
        (NOW_TS - 1, outlook.id),
    )
    database.commit()

    for _ in range(10):
        _poll_mail(using, reach)
        position = source_positions.find(database, outlook.id, "mail")
        if position is not None and position.cursor is None:
            break

    resources = [
        row[0]
        for row in database.execute(
            "SELECT resource FROM proactive_observations WHERE source='mail.changed'"
        ).fetchall()
    ]
    assert "msg-client-1" in resources


def test_self_hosted_mail_poll_wakes_calendar_offers_job(database: sqlite3.Connection) -> None:
    gmail = _account(database, "google", tuple(GOOGLE_SCOPES))
    fake = FakeGoogle()
    save_tokens(gmail.id, fake.signed_in("dana@acme.com"))
    using = Using(database, Providers(fake.provider()), _now)
    reach = reach_by_id(using, gmail.id)
    assert reach is not None

    database.execute("UPDATE jobs SET next_run_at=? WHERE id=?", (NOW_TS + 900, offers.JOB))
    database.commit()

    _poll_mail(using, reach)

    fake.mailbox("dana@acme.com").add(
        Mail(
            thread_id="thread-offer-1",
            sender="priya@client.example",
            to="dana@acme.com",
            subject="Re: Times for Thursday",
            text="2pm works for me.",
            received=int(NOW_TS * 1000) + 1000,
        )
    )
    database.execute(
        "UPDATE source_positions SET next_at=? WHERE connection_id=? AND product='mail'",
        (NOW_TS - 1, gmail.id),
    )
    database.commit()

    _poll_mail(using, reach)

    next_run = database.execute("SELECT next_run_at FROM jobs WHERE id=?", (offers.JOB,)).fetchone()
    assert next_run is not None
    assert next_run[0] <= NOW_TS
