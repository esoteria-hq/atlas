"""Tests for GitHub ambient webhook observations and event authority."""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas.api import github_event_context, github_events
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.store import (
    coding_job_repositories,
    coding_jobs,
    connections,
    observations,
    routines,
    sessions,
    tasks,
)
from atlas.store import github as selections
from atlas.store import github_events as github_events_store
from atlas.store.db import connect
from tests.fakes.clock import MovableClock

type Json = dict[str, Any]

SECRET = "github-triggers-webhook-secret"
APP_CLIENT = "Iv1.atlas-app"
ROUTE = "a" * 32


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 12, 19, 18, 0, tzinfo=UTC))


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def github_connection(database: sqlite3.Connection, clock: MovableClock) -> connections.Connection:
    now = clock().timestamp()
    account = connections.save_connection(
        database,
        provider="github",
        address="octocat",
        name="Octocat",
        scopes=("repo", "read:org"),
        now=now,
    )
    save_tokens(account.id, Tokens("gho_test_token", "", now + 3600.0, ("repo", "read:org")))
    selections.select(database, account.id, [1])
    return account


@pytest.fixture
def webhook_client(
    database: sqlite3.Connection,
    clock: MovableClock,
    github_connection: connections.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("GITHUB_APP_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("GITHUB_APP_CLIENT_ID", APP_CLIENT)
    github_events_store.routed(
        database, github_connection.id, ROUTE, ("7",), "42", now=clock().timestamp()
    )
    app = FastAPI()
    github_events.add_routes(app, database, clock)
    with TestClient(app) as client:
        yield client


def _base(
    *,
    sender_id: int = 99,
    sender_login: str = "dana",
    repository: int = 1,
    full_name: str = "acme/private",
) -> Json:
    sender: Json = {"login": sender_login, "type": "User"}
    if sender_id:
        sender["id"] = sender_id
    return {
        "repository": {"id": repository, "full_name": full_name},
        "installation": {"id": 7},
        "sender": sender,
    }


def _deliver(client: TestClient, event: str, body: Json, *, delivery: str) -> Any:
    raw = json.dumps(body).encode("utf-8")
    signed = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(
        f"/events/github/{ROUTE}",
        content=raw,
        headers={
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery,
            "X-Hub-Signature-256": signed,
        },
    )


def _stored_observations(database: sqlite3.Connection) -> list[tuple[str, str, str, Json]]:
    rows = database.execute(
        "SELECT source, resource, version, context_json FROM proactive_observations "
        "ORDER BY received_at, rowid"
    ).fetchall()
    return [(str(r[0]), str(r[1]), str(r[2]), cast(Json, json.loads(r[3]))) for r in rows]


def _pr_body(action: str, number: int, title: str, **extra: Any) -> Json:
    return {
        "action": action,
        "number": number,
        "pull_request": {
            "number": number,
            "title": title,
            "html_url": f"https://github.com/acme/private/pull/{number}",
            **extra,
        },
        **_base(),
    }


def _seed_coding_job_pr(
    database: sqlite3.Connection, connection_id: str, pr_number: int, now: float
) -> None:
    sessions.create_session(database, "s1", source="chat", model="test-model", now=now)
    message_id = sessions.add_message(database, "s1", sessions.Message("user", "Fix bug"), now=now)
    task = tasks.begin(
        database,
        session_id="s1",
        message_id=message_id,
        instruction="Fix bug",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=now,
    )
    coding_jobs.started(
        database,
        coding_jobs.Job(
            job_id="job-1",
            task_id=task.id,
            agent="codex",
            place="cloud_computer",
            repo="acme/private",
            title="Fix bug",
            work_branch="atlas/job-1",
            started_at=now,
            result=None,
        ),
        give_up_at=now + 3600.0,
    )
    job_repo = coding_job_repositories.JobRepository(
        job_id="job-1",
        task_id=task.id,
        connection_id=connection_id,
        repository_id=1,
        full_name="acme/private",
        base_branch="main",
        base_commit="c" * 40,
        draft=False,
        made_at=now,
    )
    coding_job_repositories.keep(database, job_repo)
    coding_job_repositories.opened(
        database, job_repo, pr_number, f"https://github.com/acme/private/pull/{pr_number}", now=now
    )


_ACTIONABLE_CASES: list[tuple[str, Json, str, str]] = [
    (
        "pull_request",
        _pr_body("opened", 15, "Add webhook routing", body="Routes GitHub webhooks."),
        "acme/private#15",
        "opened",
    ),
    (
        "pull_request",
        _pr_body("review_requested", 16, "Refactor auth"),
        "acme/private#16",
        "review_requested",
    ),
    (
        "pull_request",
        _pr_body("closed", 17, "Ship release", merged=True),
        "acme/private#17",
        "closed",
    ),
    (
        "pull_request_review",
        {
            "action": "submitted",
            "review": {
                "id": 70,
                "state": "changes_requested",
                "body": "Please add a timeout test.",
                "user": {"login": "dana"},
                "html_url": "https://github.com/acme/private/pull/18#pullrequestreview-70",
            },
            "pull_request": {"number": 18, "title": "Fix timeout"},
            **_base(),
        },
        "acme/private#18",
        "submitted",
    ),
    (
        "pull_request_review_comment",
        {
            "action": "created",
            "comment": {
                "id": 80,
                "body": "Guard against empty list here.",
                "user": {"login": "dana"},
                "html_url": "https://github.com/acme/private/pull/19#discussion_r80",
            },
            "pull_request": {"number": 19, "title": "Handle empty list"},
            **_base(),
        },
        "acme/private#19",
        "created",
    ),
    (
        "issue_comment",
        {
            "action": "created",
            "issue": {"number": 20, "title": "Login error on Safari"},
            "comment": {
                "id": 81,
                "body": "Reproduced on macOS 15.",
                "user": {"login": "dana"},
                "html_url": "https://github.com/acme/private/issues/20#issuecomment-81",
            },
            **_base(),
        },
        "acme/private#20",
        "created",
    ),
    (
        "issues",
        {
            "action": "assigned",
            "issue": {
                "number": 21,
                "title": "Investigate billing lag",
                "body": "Webhook latency spiked.",
                "html_url": "https://github.com/acme/private/issues/21",
            },
            **_base(),
        },
        "acme/private#21",
        "assigned",
    ),
    (
        "check_run",
        {
            "action": "completed",
            "check_run": {
                "id": 5,
                "name": "pytest",
                "conclusion": "failure",
                "html_url": "https://github.com/acme/private/runs/5",
                "output": {"title": "1 failed", "summary": "test_login failed"},
                "pull_requests": [{"number": 22}],
            },
            **_base(sender_id=101, sender_login="github-actions[bot]"),
        },
        "acme/private#22",
        "completed",
    ),
    (
        "check_suite",
        {
            "action": "completed",
            "check_suite": {
                "id": 11,
                "conclusion": "timed_out",
                "app": {"name": "GitHub Actions"},
                "pull_requests": [],
            },
            **_base(sender_id=101, sender_login="github-actions[bot]"),
        },
        "acme/private:check_suite",
        "completed",
    ),
]


@pytest.mark.parametrize("case", _ACTIONABLE_CASES)
def test_actionable_non_coding_job_webhooks_emit_github_observations(
    webhook_client: TestClient,
    database: sqlite3.Connection,
    github_connection: connections.Connection,
    case: tuple[str, Json, str, str],
) -> None:
    event, body, expected_resource, expected_action = case
    response = _deliver(webhook_client, event, body, delivery=f"del-{event}-{expected_action}")

    assert response.status_code == 200
    assert response.json() == {"accepted": True, "duplicate": False}
    rows = _stored_observations(database)
    assert len(rows) == 1
    source, resource, version, context = rows[0]
    assert (source, resource, version) == (
        "github.event",
        expected_resource,
        f"del-{event}-{expected_action}",
    )
    assert context["repo"] == "acme/private"
    assert context["event"] == event
    assert context["action"] == expected_action
    assert context["route"] == ROUTE
    assert context["transport"] == "webhook"
    assert context["account_grants"] == observations.grants_of(github_connection)


def test_webhook_skips_self_authored_non_actionable_and_bounds_body_excerpt(
    webhook_client: TestClient, database: sqlite3.Connection
) -> None:
    skipped: list[tuple[str, Json]] = [
        (
            "pull_request",
            {
                **_pr_body("opened", 30, "My PR"),
                **_base(sender_id=42, sender_login="someone-else"),
            },
        ),
        (
            "pull_request",
            {
                **_pr_body("opened", 31, "My PR by login"),
                **_base(sender_id=0, sender_login="octocat"),
            },
        ),
        (
            "issue_comment",
            {
                "action": "created",
                "issue": {"number": 32, "title": "App comment"},
                "comment": {
                    "id": 99,
                    "body": "Atlas automated comment",
                    "performed_via_github_app": {"id": 1, "client_id": APP_CLIENT, "slug": "atlas"},
                },
                **_base(),
            },
        ),
        ("pull_request", _pr_body("synchronize", 33, "Pushed commit")),
        (
            "check_run",
            {
                "action": "completed",
                "check_run": {
                    "id": 6,
                    "name": "pytest",
                    "conclusion": "success",
                    "pull_requests": [{"number": 34}],
                },
                **_base(),
            },
        ),
        ("push", {"ref": "refs/heads/main", "after": "abc123", **_base()}),
    ]
    for idx, (event, payload) in enumerate(skipped, start=1):
        assert _deliver(webhook_client, event, payload, delivery=f"skip-{idx}").json() == {
            "accepted": True,
            "duplicate": False,
        }
    assert _stored_observations(database) == []

    long_issue: Json = {
        "action": "opened",
        "issue": {
            "number": 40,
            "title": "Long issue",
            "body": "x" * 3000,
            "html_url": "https://github.com/acme/private/issues/40",
        },
        **_base(),
    }
    assert _deliver(webhook_client, "issues", long_issue, delivery="long-1").json() == {
        "accepted": True,
        "duplicate": False,
    }
    assert _deliver(webhook_client, "issues", long_issue, delivery="long-1").json() == {
        "accepted": True,
        "duplicate": True,
    }
    rows = _stored_observations(database)
    assert len(rows) == 1
    assert len(str(rows[0][3]["body_excerpt"])) == 1500


def test_coding_job_pr_and_matching_github_routine_do_not_double_wake(
    webhook_client: TestClient,
    database: sqlite3.Connection,
    github_connection: connections.Connection,
    clock: MovableClock,
) -> None:
    now = clock().timestamp()
    _seed_coding_job_pr(database, github_connection.id, 9, now)

    ci_on_job_pr: Json = {
        "action": "completed",
        "check_run": {
            "id": 5,
            "name": "test",
            "head_sha": "abc1234",
            "status": "completed",
            "conclusion": "failure",
            "pull_requests": [{"number": 9}],
        },
        **_base(),
    }
    pr_closed_on_job_pr = _pr_body("closed", 9, "Fix bug", merged=True)
    assert (
        _deliver(webhook_client, "check_run", ci_on_job_pr, delivery="job-ci-1").status_code == 200
    )
    assert (
        _deliver(
            webhook_client, "pull_request", pr_closed_on_job_pr, delivery="job-pr-1"
        ).status_code
        == 200
    )

    routines.save(
        database,
        routine_id=None,
        name="Watch assigned issues",
        instruction="Triage assigned issues.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=now - 10.0,
        trigger_json=json.dumps(
            {
                "kind": "github",
                "repo": "acme/private",
                "connection_id": github_connection.id,
                "repository_id": 1,
                "events": ["issue-assigned"],
                "user_allowlist": ["dana"],
            }
        ),
    )
    assigned_issue: Json = {
        "action": "assigned",
        "issue": {"number": 50, "title": "Triage me", "user": {"login": "dana"}},
        "assignee": {"login": "octocat"},
        **_base(),
    }
    assert (
        _deliver(webhook_client, "issues", assigned_issue, delivery="routine-1").status_code == 200
    )
    assert _stored_observations(database) == []


def test_github_event_context_verifies_connected_account_authority(
    database: sqlite3.Connection,
    clock: MovableClock,
    github_connection: connections.Connection,
) -> None:
    now = clock().timestamp()
    obs = observations.Observation(
        source=github_events.GITHUB_SOURCE,
        connection_id=github_connection.id,
        resource="acme/private#1",
        version="del-auth-1",
        occurred_at=now,
        context={"account_grants": observations.grants_of(github_connection)},
    )
    assert github_event_context.current(database, obs) is True

    connections.mark_needs_reconnect(
        database, github_connection, "Token revoked.", reason=None, now=now + 1
    )
    assert github_event_context.current(database, obs) is False

    stale_grants = observations.Observation(
        source=github_events.GITHUB_SOURCE,
        connection_id=github_connection.id,
        resource="acme/private#2",
        version="del-auth-2",
        occurred_at=now,
        context={"account_grants": "stale-grants-hash"},
    )
    connections.save_connection(
        database,
        provider="github",
        address="octocat",
        name="Octocat",
        scopes=("repo", "read:org"),
        now=now + 2,
    )
    assert github_event_context.current(database, obs) is True
    assert github_event_context.current(database, stale_grants) is False
