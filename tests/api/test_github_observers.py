"""Tests for GitHub incremental untold polling fallback and 403 selected-repository fallback."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx
import pytest

from atlas.api import github_observers
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.store import (
    connections,
    observations,
    passed_over,
    source_positions,
    source_wakes,
)
from atlas.store import github as selections
from atlas.store import github_events as github_events_store
from atlas.store.db import connect
from tests.fakes.clock import MovableClock

type Json = dict[str, Any]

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


class _PollingTransport(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.notifications_status = 200
        self.notifications: list[Json] = []
        self.repos: list[Json] = [
            {"id": i, "full_name": name}
            for i, name in enumerate(
                [
                    "acme/private",
                    "acme/two",
                    "acme/three",
                    "acme/four",
                    "acme/five",
                    "acme/six",
                    "acme/seven",
                ],
                start=1,
            )
        ]
        self.repo_issues: dict[str, list[Json]] = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/notifications":
            if self.notifications_status != 200:
                return httpx.Response(
                    self.notifications_status,
                    json={"message": "Resource not accessible by personal access token"},
                )
            return httpx.Response(200, json=self.notifications)
        if path == "/user/repos":
            return httpx.Response(200, json=self.repos)
        if path.startswith("/repos/") and path.endswith("/issues"):
            full_name = path.removeprefix("/repos/").removesuffix("/issues")
            return httpx.Response(200, json=self.repo_issues.get(full_name, []))
        return httpx.Response(404, json={"message": "Not Found"})


def _github_reach(
    database: sqlite3.Connection,
    clock: MovableClock,
    account: connections.Connection,
    transport: _PollingTransport,
) -> Any:
    provider = Provider(
        OAuthApp(
            "github",
            "GitHub",
            "github-id",
            "github-secret",
            "https://github.com/login/oauth/authorize",
            "https://github.com/login/oauth/access_token",
            ("offline_access",),
        ),
        httpx.AsyncClient(transport=transport),
    )
    reach = reach_by_id(Using(database, Providers(provider), clock), account.id)
    assert reach is not None
    return reach


def _collect(
    database: sqlite3.Connection,
    clock: MovableClock,
    account: connections.Connection,
    transport: _PollingTransport,
) -> None:
    asyncio.run(github_observers.collect(_github_reach(database, clock, account, transport)))


def _stored_observations(database: sqlite3.Connection) -> list[tuple[str, str, str, Json]]:
    rows = database.execute(
        "SELECT source, resource, version, context_json FROM proactive_observations "
        "ORDER BY received_at, rowid"
    ).fetchall()
    return [(str(r[0]), str(r[1]), str(r[2]), cast(Json, json.loads(r[3]))) for r in rows]


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _notif(notif_id: str, ts: float, title: str = "Update", **extra: str) -> Json:
    return {
        "id": notif_id,
        "reason": extra.get("reason", "mention"),
        "updated_at": _iso(ts),
        "subject": {
            "type": extra.get("subject_type", "Issue"),
            "title": title,
            "url": extra.get("url", "https://api.github.com/repos/acme/private/issues/1"),
        },
        "repository": {"full_name": "acme/private", "html_url": "https://github.com/acme/private"},
    }


def test_untold_polling_first_run_guard_cadence_and_notifications(
    database: sqlite3.Connection,
    clock: MovableClock,
    github_connection: connections.Connection,
) -> None:
    transport = _PollingTransport()
    t0 = clock().timestamp()

    _collect(database, clock, github_connection, transport)

    assert transport.requests == []
    assert _stored_observations(database) == []
    position = source_positions.find(database, github_connection.id, github_observers.UNTOLD_KEY)
    assert position is not None
    assert position.marker == str(t0)
    assert position.next_at == t0 + github_observers.READ_UNTOLD_GITHUB_EVERY
    baseline = passed_over.matching(database, source="github")
    assert len(baseline) == 1
    assert (baseline[0].item.reason, baseline[0].item.container) == (
        "baseline",
        github_observers.UNTOLD_ROUTE,
    )

    clock.now += timedelta(seconds=60)
    _collect(database, clock, github_connection, transport)
    assert transport.requests == []

    clock.now += timedelta(seconds=200)
    new_ts = t0 + 120
    transport.notifications = [
        _notif("old-1", t0 - 10, title="Before baseline"),
        _notif(
            "new-2",
            new_ts,
            reason="review_requested",
            subject_type="PullRequest",
            title="Review auth fix",
            url="https://api.github.com/repos/acme/private/pulls/44",
        ),
    ]

    _collect(database, clock, github_connection, transport)

    assert len(transport.requests) == 1
    assert transport.requests[0].url.path == "/notifications"
    assert transport.requests[0].url.params["participating"] == "true"
    rows = _stored_observations(database)
    assert len(rows) == 1
    source, resource, version, context = rows[0]
    assert (source, resource, version) == (
        "github.event",
        "acme/private#44",
        f"notif:new-2:{_iso(new_ts)}",
    )
    assert context["repo"] == "acme/private"
    assert context["event"] == "notification"
    assert context["reason"] == "review_requested"
    assert context["subject_type"] == "PullRequest"
    assert context["title"] == "Review auth fix"
    assert context["url"] == "https://github.com/acme/private/pull/44"
    assert context["route"] == github_observers.UNTOLD_ROUTE
    assert context["transport"] == "untold_poll"
    assert context["account_grants"] == observations.grants_of(github_connection)

    updated_pos = source_positions.find(database, github_connection.id, github_observers.UNTOLD_KEY)
    assert updated_pos is not None
    assert updated_pos.marker == str(new_ts)
    assert updated_pos.problem is None


def test_untold_polling_skips_when_webhook_route_active_and_caps_per_pass(
    database: sqlite3.Connection,
    clock: MovableClock,
    github_connection: connections.Connection,
) -> None:
    transport = _PollingTransport()
    github_events_store.routed(
        database, github_connection.id, ROUTE, ("7",), "42", now=clock().timestamp()
    )
    _collect(database, clock, github_connection, transport)
    assert (
        source_positions.find(database, github_connection.id, github_observers.UNTOLD_KEY) is None
    )
    assert transport.requests == []

    github_events_store.unrouted(database, github_connection.id)
    t0 = clock().timestamp()
    _collect(database, clock, github_connection, transport)
    assert _stored_observations(database) == []

    transport.notifications = [
        _notif(
            f"n-{i}",
            t0 + i,
            title=f"Item {i}",
            url=f"https://api.github.com/repos/acme/private/issues/{i}",
        )
        for i in range(1, 21)
    ]
    source_wakes.wake(
        database, github_connection.id, github_observers.UNTOLD_KEY, clock().timestamp()
    )
    _collect(database, clock, github_connection, transport)
    assert len(_stored_observations(database)) == github_observers.MAX_PER_PASS

    clock.now += timedelta(seconds=github_observers.READ_UNTOLD_GITHUB_EVERY + 1)
    _collect(database, clock, github_connection, transport)
    assert len(_stored_observations(database)) == 20


def test_untold_polling_falls_back_to_selected_repos_on_403_capped_at_five(
    database: sqlite3.Connection,
    clock: MovableClock,
    github_connection: connections.Connection,
) -> None:
    selections.select(database, github_connection.id, [1, 2, 3, 4, 5, 6, 7])
    transport = _PollingTransport()
    transport.notifications_status = 403
    t0 = clock().timestamp()

    _collect(database, clock, github_connection, transport)
    clock.now += timedelta(seconds=github_observers.READ_UNTOLD_GITHUB_EVERY + 1)

    updated_iso, created_iso = _iso(t0 + 60), _iso(t0 - 60)
    transport.repo_issues["acme/private"] = [
        {
            "id": 701,
            "number": 71,
            "state": "open",
            "title": "Fix Mac polling",
            "body": "Needs fallback when notifications scope is absent.",
            "html_url": "https://github.com/acme/private/pull/71",
            "created_at": created_iso,
            "updated_at": updated_iso,
            "user": {"id": 99, "login": "dana"},
            "pull_request": {"url": "https://api.github.com/repos/acme/private/pulls/71"},
        }
    ]
    transport.repo_issues["acme/six"] = [
        {
            "id": 706,
            "number": 76,
            "state": "open",
            "title": "Should not be polled due to 5 repo cap",
            "html_url": "https://github.com/acme/six/issues/76",
            "created_at": created_iso,
            "updated_at": updated_iso,
            "user": {"id": 99, "login": "dana"},
        }
    ]

    _collect(database, clock, github_connection, transport)

    polled_repos = [
        req.url.path for req in transport.requests if req.url.path.startswith("/repos/")
    ]
    assert len(polled_repos) == 5
    assert "/repos/acme/six/issues" not in polled_repos
    rows = _stored_observations(database)
    assert len(rows) == 1
    source, resource, version, context = rows[0]
    assert (source, resource, version) == (
        "github.event",
        "acme/private#71",
        f"repo:701:{updated_iso}",
    )
    assert context["subject_type"] == "PullRequest"
    assert context["transport"] == "untold_poll"
    assert context["route"] == github_observers.UNTOLD_ROUTE

    position = source_positions.find(database, github_connection.id, github_observers.UNTOLD_KEY)
    assert position is not None
    assert position.problem is None
    assert position.marker == str(t0 + 60)


def test_untold_polling_handles_non_github_empty_repos_and_server_errors(
    database: sqlite3.Connection,
    clock: MovableClock,
    github_connection: connections.Connection,
) -> None:
    now = clock().timestamp()
    linear = connections.save_connection(
        database,
        provider="linear",
        address="user@acme.com",
        name="User",
        scopes=("read",),
        now=now,
    )
    transport = _PollingTransport()
    linear_provider = Provider(
        OAuthApp(
            "linear",
            "Linear",
            "linear-id",
            "linear-secret",
            "https://linear.app/oauth/authorize",
            "https://api.linear.app/oauth/token",
            ("read",),
        ),
        httpx.AsyncClient(transport=transport),
    )
    linear_reach = reach_by_id(Using(database, Providers(linear_provider), clock), linear.id)
    assert linear_reach is not None
    asyncio.run(github_observers.collect(linear_reach))
    assert source_positions.find(database, linear.id, github_observers.UNTOLD_KEY) is None
    assert transport.requests == []

    selections.select(database, github_connection.id, [])
    transport.notifications_status = 403
    _collect(database, clock, github_connection, transport)
    clock.now += timedelta(seconds=github_observers.READ_UNTOLD_GITHUB_EVERY + 1)
    _collect(database, clock, github_connection, transport)
    pos = source_positions.find(database, github_connection.id, github_observers.UNTOLD_KEY)
    assert pos is not None and pos.problem is None

    transport.notifications_status = 502
    clock.now += timedelta(seconds=github_observers.READ_UNTOLD_GITHUB_EVERY + 1)
    _collect(database, clock, github_connection, transport)
    failed_pos = source_positions.find(database, github_connection.id, github_observers.UNTOLD_KEY)
    assert failed_pos is not None and failed_pos.problem is not None
