"""Self-hosted P0.2a: binding-aware Rounds and untold incremental cursor polling for Google
Calendar/Drive, Microsoft Calendar/OneDrive, and Linear."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas.api import (
    google_event_context,
    google_observers,
    google_source_health,
    graph_event_context,
    graph_observers,
    graph_source_health,
    linear_event_context,
    linear_startup,
)
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import google_event_bindings, graph_event_bindings, slack_events
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.proactive import round_messages
from atlas.store import db, github_events, observations, sessions, source_positions, tasks
from atlas.store.connections import Connection as Account
from atlas.store.connections import save_connection
from atlas.workspace import Workspace
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import DriveFile
from tests.fakes.onedrive_files import OneDriveFile
from tests.fakes.outlook_calendar import OutlookEvent

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(b"p" * 32).decode())
    with closing(db.connect()) as conn:
        yield conn


def _account(
    database: sqlite3.Connection,
    provider: str,
    scopes: tuple[str, ...],
    *,
    address: str = "dana@acme.com",
    key: str | None = None,
    workspace: Workspace | None = None,
) -> Account:
    return save_connection(
        database,
        provider=provider,
        address=address,
        name="Dana",
        scopes=scopes,
        now=NOW_TS,
        key=key,
        workspace=workspace,
    )


def _task(database: sqlite3.Connection, *, now: float = NOW_TS) -> tasks.Task:
    sessions.create_session(database, "sess-p02a", source="event", model="test", now=now)
    msg = sessions.add_message(
        database, "sess-p02a", sessions.Message(role="user", content="check"), now=now
    )
    return tasks.begin(
        database,
        session_id="sess-p02a",
        message_id=msg,
        instruction="check",
        trigger="event",
        toolset="chat",
        owner="eng-1",
        now=now,
    )


def _observation(database: sqlite3.Connection, source: str) -> observations.Observation:
    row = database.execute(
        "SELECT source, connection_id, resource, version, occurred_at, context_json "
        "FROM proactive_observations WHERE source=? ORDER BY sequence DESC LIMIT 1",
        (source,),
    ).fetchone()
    assert row is not None, f"missing observation for {source}"
    return observations.Observation(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]))


def test_rounds_include_unrouted_slack_github_and_teams_and_exclude_them_once_bound(
    database: sqlite3.Connection,
) -> None:
    slack = _account(
        database,
        "slack",
        ("channels:history",),
        workspace=Workspace("T1", "Acme", "acme.slack.com"),
    )
    gh = _account(database, "github", ("repo",), address="octocat")
    ms = _account(database, "microsoft", tuple(MICROSOFT_SCOPES), address="dana@contoso.com")
    google = _account(database, "google", tuple(GOOGLE_SCOPES), address="dana@gmail.com")

    assert round_messages.has_anything(database) is True
    first = round_messages.opening(database, None, NOW_TS, now=NOW_TS)
    assert (slack.id, "Messages") in first.apps
    assert (gh.id, "Repositories") in first.apps
    assert (ms.id, "Teams") in first.apps
    assert (ms.id, "Outlook") not in first.apps
    assert (ms.id, "Calendar") not in first.apps
    assert (ms.id, "OneDrive") not in first.apps
    assert (google.id, "Gmail") not in first.apps

    slack_events.save(
        "a" * 32,
        slack_events.Binding(
            connection_id=slack.id,
            workspace_id="T1",
            user_id="U12345678",
            channel_ids=("C12345678",),
            secret="s" * 24,
            revision=1,
        ),
    )
    github_events.routed(database, gh.id, "b" * 32, ("7",), "octocat", now=NOW_TS)
    graph_event_bindings.save(
        "c" * 32,
        graph_event_bindings.Binding(
            connection_id=ms.id,
            resource="chats/chat-1/messages",
            product="teams",
            subscription_id="sub-1",
            client_state="s" * 32,
            revision=1,
            notification_url="https://atlas.example/events/graph/" + "c" * 32,
            expires_at=NOW_TS + 3600,
            tenant_id="tenant-1",
        ),
    )

    google_event_bindings.save(
        "d" * 32,
        google_event_bindings.Binding(
            connection_id=google.id,
            product="calendar",
            resources=("primary",),
            callback_url="https://atlas.example/events/google/" + "d" * 32,
            revision=1,
        ),
    )
    google_event_bindings.save(
        "e" * 32,
        google_event_bindings.Binding(
            connection_id=google.id,
            product="drive",
            resources=("drive",),
            callback_url="https://atlas.example/events/google/" + "e" * 32,
            revision=1,
        ),
    )

    assert round_messages.has_anything(database) is False
    second = round_messages.opening(database, None, NOW_TS, now=NOW_TS)
    assert second.apps == []


def test_untold_google_calendar_and_drive_poll_incrementally_and_pass_fresh_read(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    google = _account(database, "google", tuple(GOOGLE_SCOPES))
    fake = FakeGoogle(clock)
    save_tokens(google.id, fake.signed_in("dana@acme.com"))

    fake.answer(
        "GET", "www.googleapis.com", "/drive/v3/changes/startPageToken", {"startPageToken": "1"}
    )

    using = Using(database, Providers(fake.provider()), clock)
    reach = reach_by_id(using, google.id)
    assert reach is not None

    # First pass seeds sync tokens quietly and schedules finite untold rest intervals.
    asyncio.run(google_observers.collect(reach))
    cal_pos = source_positions.find(database, google.id, "google:untold:calendar:primary")
    drive_pos = source_positions.find(database, google.id, "google:untold:drive:my-drive")
    assert cal_pos is not None and cal_pos.next_at < source_positions.UNTIL_WOKEN
    assert drive_pos is not None and drive_pos.next_at < source_positions.UNTIL_WOKEN
    assert (
        database.execute(
            "SELECT COUNT(*) FROM proactive_observations "
            "WHERE source IN ('google.calendar','google.drive')"
        ).fetchone()[0]
        == 0
    )

    # New calendar event + modified Drive file arrive on the next untold poll.
    clock.now = NOW + timedelta(minutes=10)
    fake.calendar("dana@acme.com").add(
        Event(
            "ev-pilot",
            "Pilot review",
            clock.now + timedelta(hours=3),
            clock.now + timedelta(hours=4),
            attendees=[("Priya <priya@client.com>", "accepted")],
        )
    )
    fake.drive("dana@acme.com").add(
        DriveFile("file-1", "Pilot SOW.docx", "text/plain", content=b"Signed SOW text")
    )
    fake.answer(
        "GET",
        "www.googleapis.com",
        "/drive/v3/changes?pageToken=1",
        {"changes": [{"fileId": "file-1", "removed": False}], "newStartPageToken": "2"},
    )

    asyncio.run(google_observers.collect(reach))

    cal_obs = _observation(database, "google.calendar")
    drive_obs = _observation(database, "google.drive")
    assert "ev-pilot" in cal_obs.resource
    assert drive_obs.resource == "file-1"

    task = _task(database, now=clock.now.timestamp())
    assert google_event_context.bound(database, cal_obs) is True
    assert google_event_context.bound(database, drive_obs) is True
    cal_fresh = asyncio.run(google_event_context.read(using, task, cal_obs, None))
    drive_fresh = asyncio.run(google_event_context.read(using, task, drive_obs, None))
    assert cal_fresh.context
    assert drive_fresh.context

    # Untold health reports last_observed_at and surfaces problems.
    cal_health = google_source_health.describe(database, google, "Calendar", clock.now.timestamp())
    assert cal_health is not None and cal_health.state == "none" and cal_health.observed is not None
    source_positions.problem(
        database, google.id, "google:untold:drive:my-drive", "Drive 503", clock.now.timestamp()
    )
    drive_health = google_source_health.describe(database, google, "Drive", clock.now.timestamp())
    assert drive_health is not None and drive_health.state == "interrupted"


def test_untold_microsoft_calendar_and_onedrive_poll_incrementally_and_pass_fresh_read(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    ms = _account(database, "microsoft", tuple(MICROSOFT_SCOPES), address="dana@contoso.com")
    fake = FakeMicrosoft(clock)
    save_tokens(ms.id, fake.signed_in("dana@contoso.com"))

    delta_1 = "https://graph.microsoft.com/v1.0/drives/drive-1/root/delta?token=t1"
    delta_2 = "https://graph.microsoft.com/v1.0/drives/drive-1/root/delta?token=t2"
    fake.answer("GET", "/me/drive", {"id": "drive-1"})
    fake.answer(
        "GET",
        "/drives/drive-1/root/delta",
        {"value": [], "@odata.deltaLink": delta_1},
    )

    using = Using(database, Providers(fake.provider()), clock)
    reach = reach_by_id(using, ms.id)
    assert reach is not None

    asyncio.run(graph_observers.collect(reach))
    cal_pos = source_positions.find(database, ms.id, "graph:untold:calendar:1")
    drive_pos = source_positions.find(database, ms.id, "graph:untold:drive:1")
    assert cal_pos is not None and cal_pos.next_at < source_positions.UNTIL_WOKEN
    assert drive_pos is not None and drive_pos.next_at < source_positions.UNTIL_WOKEN

    clock.now = NOW + timedelta(minutes=10)
    fake.calendar("dana@contoso.com").add(
        OutlookEvent(
            "ms-ev-1",
            "Renewal sync",
            clock.now + timedelta(hours=3),
            clock.now + timedelta(hours=4),
            attendees=[("Priya <priya@client.com>", "accepted")],
        )
    )
    fake.drive("dana@contoso.com").add(
        OneDriveFile("od-file-1", "Renewal.docx", content=b"Renewal terms", drive_id="drive-1")
    )
    fake.answer(
        "GET",
        "/drives/drive-1/root/delta",
        {
            "value": [{"id": "od-file-1", "name": "Renewal.docx", "file": {}}],
            "@odata.deltaLink": delta_2,
        },
    )

    asyncio.run(graph_observers.collect(reach))

    cal_obs = _observation(database, "graph.calendar")
    drive_obs = _observation(database, "graph.drive")
    assert cal_obs.resource == "me/events/ms-ev-1"
    assert drive_obs.resource == "drives/drive-1/items/od-file-1"

    task = _task(database, now=clock.now.timestamp())
    assert graph_event_context.bound(database, cal_obs) is True
    assert graph_event_context.bound(database, drive_obs) is True
    cal_fresh = asyncio.run(graph_event_context.read(using, task, cal_obs, None))
    drive_fresh = asyncio.run(graph_event_context.read(using, task, drive_obs, None))
    assert cal_fresh.context
    assert drive_fresh.context

    cal_health = graph_source_health.describe(database, ms, "Calendar", clock.now.timestamp())
    assert cal_health is not None and cal_health.state == "none" and cal_health.observed is not None
    source_positions.problem(
        database, ms.id, "graph:untold:drive:1", "Graph 503", clock.now.timestamp()
    )
    drive_health = graph_source_health.describe(database, ms, "OneDrive", clock.now.timestamp())
    assert drive_health is not None and drive_health.state == "interrupted"


def _linear_provider(
    issues_in_window: list[dict[str, Any]],
    captured_filters: list[dict[str, Any]] | None = None,
) -> Provider:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        query = str(body["query"])
        if "AtlasStartupIssues" in query:
            if captured_filters is not None:
                captured_filters.append(dict(body["variables"]["filter"]))
            return httpx.Response(
                200,
                json={
                    "data": {
                        "issues": {
                            "nodes": list(issues_in_window),
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        }
                    }
                },
            )
        if "AtlasIssueInvolvement" in query:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "issue": {
                            "id": "issue-42",
                            "assignee": {"id": "member-1"},
                            "creator": {"id": "member-1"},
                            "subscribers": {"nodes": []},
                        }
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "issue": {
                        "id": "issue-42",
                        "identifier": "ENG-42",
                        "title": "Fix self-hosted sync",
                        "description": "Make Linear poll when unrouted.",
                        "updatedAt": "2026-12-08T12:05:00Z",
                        "url": "https://linear.app/acme/issue/ENG-42",
                        "state": {"id": "st-1", "name": "In Progress", "type": "started"},
                        "team": {"id": "team-1", "key": "ENG", "name": "Engineering"},
                        "project": None,
                        "assignee": {"id": "member-1", "name": "Dana", "email": "dana@acme.com"},
                        "creator": {"id": "member-1", "name": "Dana", "email": "dana@acme.com"},
                        "labels": {"nodes": []},
                        "comments": {"nodes": []},
                    }
                }
            },
        )

    app = OAuthApp(
        provider="linear",
        name="Linear",
        client_id="cid",
        client_secret="sec",
        authorize_url="https://linear.app/oauth/authorize",
        token_url="https://api.linear.app/oauth/token",
        scopes=("read",),
    )
    return Provider(app=app, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_untold_linear_issues_poll_incrementally_and_pass_fresh_read(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    linear_account = _account(
        database,
        "linear",
        ("read",),
        address="dana@acme.com",
        key="member-1",
        workspace=Workspace("org-1", "Acme", "acme"),
    )
    save_tokens(
        linear_account.id,
        Tokens(
            access_token="lin-tok",
            refresh_token="lin-ref",
            expires_at=NOW_TS + 86400,
            scopes=("read",),
        ),
    )
    issues_in_window: list[dict[str, Any]] = []
    using = Using(database, Providers(_linear_provider(issues_in_window)), clock)
    reach = reach_by_id(using, linear_account.id)
    assert reach is not None

    asyncio.run(linear_startup.collect(reach))
    pos = source_positions.find(database, linear_account.id, "linear:untold")
    assert pos is not None and pos.next_at < source_positions.UNTIL_WOKEN

    clock.now = NOW + timedelta(minutes=10)
    issues_in_window.append(
        {
            "id": "issue-42",
            "updatedAt": "2026-12-08T12:05:00Z",
            "team": {"id": "team-1"},
            "project": None,
            "assignee": {"id": "member-1"},
            "creator": {"id": "member-1"},
            "subscribers": {"nodes": []},
        }
    )

    asyncio.run(linear_startup.collect(reach))

    obs = _observation(database, "linear.issue")
    assert obs.resource == "issue-42"
    task = _task(database, now=clock.now.timestamp())
    assert linear_event_context.bound(database, obs) is True
    fresh = asyncio.run(linear_event_context.read(using, task, obs, None))
    assert fresh.context["current_issue"]["issue"]["identifier"] == "ENG-42"


def test_untold_linear_extracts_member_id_from_workspace_account_key(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    linear_account = _account(
        database,
        "linear",
        ("read",),
        address="dana@acme.com",
        key="org-1:member-1",
        workspace=Workspace("org-1", "Acme", "acme"),
    )
    empty_member = _account(
        database,
        "linear",
        ("read",),
        address="empty@acme.com",
        key="org-1:",
        workspace=Workspace("org-1", "Acme", "acme"),
    )
    bound = linear_startup.untold_binding(linear_account)
    assert bound is not None and bound.member_id == "member-1"
    assert linear_startup.untold_binding(empty_member) is None

    save_tokens(
        linear_account.id,
        Tokens(
            access_token="lin-tok",
            refresh_token="lin-ref",
            expires_at=NOW_TS + 86400,
            scopes=("read",),
        ),
    )
    captured_filters: list[dict[str, Any]] = []
    issues_in_window: list[dict[str, Any]] = []
    using = Using(database, Providers(_linear_provider(issues_in_window, captured_filters)), clock)
    reach = reach_by_id(using, linear_account.id)
    assert reach is not None

    asyncio.run(linear_startup.collect(reach))
    clock.now = NOW + timedelta(minutes=10)
    asyncio.run(linear_startup.collect(reach))

    assert len(captured_filters) == 1
    assert captured_filters[0]["or"][0]["assignee"]["id"]["eq"] == "member-1"
