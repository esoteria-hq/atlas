"""Web sandboxed MCP App serving (`GET /mcp-apps/{card_id}`) and helper-bubbled read-only
MCP App widgets (`bubble_helper_mcp_card`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas.api import auth
from atlas.api.contracts.mcp_apps import McpAppCardPayload
from atlas.api.mcp_app_web import (
    VIEW_TOKEN_TTL_SECONDS,
    bubble_helper_mcp_card,
    issue_mcp_app_view_token,
    mount_mcp_app_web_routes,
)
from atlas.bearer import AUTH_COOKIE
from atlas.store import mcp_app_cards
from atlas.store import sessions as stored_sessions
from atlas.store.db import open_database

APP_HTML = (
    "<!doctype html><html><head><style>body{margin:0}</style></head>"
    "<body><div id='widget'>Revenue Forecast</div>"
    "<script>window.parent.postMessage({type:'ui/size',height:960},'*')</script>"
    "</body></html>"
)
SIGNING_SECRET = b"test-mcp-app-web-signing-secret-32b"


class FakeClock:
    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeSessions:
    def __init__(self) -> None:
        self.published: list[tuple[str, McpAppCardPayload]] = []

    def publish(self, session_id: str, payload: McpAppCardPayload) -> None:
        self.published.append((session_id, payload))


@pytest.fixture
def web_env() -> Iterator[tuple[sqlite3.Connection, TestClient, FakeClock, str]]:
    clock = FakeClock()
    with closing(open_database()) as database:
        stored_sessions.create_session(
            database, "sess-parent", source="chat", model="gpt-5", now=clock.now
        )
        stored_sessions.create_session(
            database, "sess-helper", source="job", model="gpt-5", now=clock.now
        )
        profile_token = "test-profile-secret-token"
        auth.save_token(profile_token)
        app = FastAPI()
        mount_mcp_app_web_routes(app, database, clock=clock, signing_secret=SIGNING_SECRET)
        with TestClient(app) as client:
            yield database, client, clock, profile_token


def _seed_card(
    database: sqlite3.Connection,
    *,
    session_id: str = "sess-parent",
    tool_call_id: str = "call-1",
    domains: tuple[list[str], list[str]] = ([], []),
    tool_result: dict[str, Any] | None = None,
) -> mcp_app_cards.McpAppCard:
    connect_domains, resource_domains = domains
    return mcp_app_cards.add(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id="conn-crm",
        server="Company CRM",
        tool="forecast_chart",
        uri="ui://crm/forecast",
        html=APP_HTML,
        connect_domains=connect_domains,
        resource_domains=resource_domains,
        tool_input={"quarter": "Q4"},
        tool_result=tool_result
        if tool_result is not None
        else {"content": [{"type": "text", "text": "Q4 forecast"}]},
        now=1_700_000_000.0,
    )


def test_serves_sealed_mcp_app_html_with_strict_sandbox_csp_via_signed_token(
    web_env: tuple[sqlite3.Connection, TestClient, FakeClock, str],
) -> None:
    database, client, clock, _ = web_env
    card = _seed_card(
        database,
        domains=(
            ["https://api.crm.example", "http://insecure.example"],
            ["https://cdn.crm.example", "javascript:alert(1)"],
        ),
    )
    token = issue_mcp_app_view_token(card.id, secret=SIGNING_SECRET, now=clock.now)

    response = client.get(f"/mcp-apps/{card.id}", params={"token": token})

    assert response.status_code == 200
    assert response.text == APP_HTML
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "private, no-store"
    csp = response.headers["content-security-policy"]
    assert csp.startswith("sandbox allow-scripts;")
    assert "allow-same-origin" not in csp
    assert "default-src 'none'" in csp
    assert "img-src data: https:" in csp
    assert "style-src 'unsafe-inline' https://cdn.crm.example" in csp
    assert "script-src 'unsafe-inline' https://cdn.crm.example" in csp
    assert "connect-src https://api.crm.example" in csp
    assert "frame-ancestors 'self'" in csp
    assert "form-action 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "frame-src 'none'" in csp
    assert "webrtc 'block'" in csp
    assert "http://insecure.example" not in csp
    assert "javascript:" not in csp


def test_serves_mcp_app_with_profile_bearer_or_cookie_and_mints_view_token(
    web_env: tuple[sqlite3.Connection, TestClient, FakeClock, str],
) -> None:
    database, client, _, profile_token = web_env
    card = _seed_card(database)

    # Bearer header authentication
    by_bearer = client.get(
        f"/mcp-apps/{card.id}",
        headers={"Authorization": f"Bearer {profile_token}"},
    )
    assert by_bearer.status_code == 200
    assert by_bearer.text == APP_HTML
    assert "connect-src" not in by_bearer.headers["content-security-policy"]

    # Same-origin cookie authentication (matching Web Canvas security)
    client.cookies.set(AUTH_COOKIE, profile_token)
    by_cookie = client.get(f"/mcp-apps/{card.id}")
    assert by_cookie.status_code == 200
    assert by_cookie.text == APP_HTML

    # Token mint endpoint returns a valid signed URL
    minted = client.post(
        f"/mcp-apps/{card.id}/token",
        headers={"Authorization": f"Bearer {profile_token}"},
    )
    assert minted.status_code == 200
    body = minted.json()
    assert body["card_id"] == card.id
    assert body["url"].startswith(f"/mcp-apps/{card.id}?token=")
    client.cookies.clear()
    fetched = client.get(body["url"])
    assert fetched.status_code == 200
    assert fetched.text == APP_HTML


def test_refuses_missing_invalid_wrong_card_or_expired_token_and_404s_unknown_card(
    web_env: tuple[sqlite3.Connection, TestClient, FakeClock, str],
) -> None:
    database, client, clock, profile_token = web_env
    card = _seed_card(database)
    other = _seed_card(database, tool_call_id="call-2")

    # Unauthenticated request -> 401
    assert client.get(f"/mcp-apps/{card.id}").status_code == 401
    assert client.post(f"/mcp-apps/{card.id}/token").status_code == 401

    # Malformed / forged token -> 401
    assert (
        client.get(f"/mcp-apps/{card.id}", params={"token": "not-a-valid-token"}).status_code == 401
    )
    valid = issue_mcp_app_view_token(card.id, secret=SIGNING_SECRET, now=clock.now)
    tampered = valid[:-1] + ("0" if valid[-1] != "0" else "1")
    assert client.get(f"/mcp-apps/{card.id}", params={"token": tampered}).status_code == 401

    # Token minted for another card -> 401
    other_token = issue_mcp_app_view_token(other.id, secret=SIGNING_SECRET, now=clock.now)
    assert client.get(f"/mcp-apps/{card.id}", params={"token": other_token}).status_code == 401

    # Expired token -> 401
    clock.now += VIEW_TOKEN_TTL_SECONDS + 5.0
    assert client.get(f"/mcp-apps/{card.id}", params={"token": valid}).status_code == 401

    # Valid auth for non-existent card -> 404
    missing_token = issue_mcp_app_view_token("missing-card", secret=SIGNING_SECRET, now=clock.now)
    assert client.get("/mcp-apps/missing-card", params={"token": missing_token}).status_code == 404
    assert (
        client.post(
            "/mcp-apps/missing-card/token",
            headers={"Authorization": f"Bearer {profile_token}"},
        ).status_code
        == 404
    )


def test_bubble_helper_mcp_card_bubbles_read_only_widget_and_deduplicates_by_card_id(
    web_env: tuple[sqlite3.Connection, TestClient, FakeClock, str],
) -> None:
    database, _, clock, _ = web_env
    sessions = FakeSessions()
    helper_card = _seed_card(
        database,
        session_id="sess-helper",
        tool_call_id="helper-call-1",
    )

    first = bubble_helper_mcp_card(
        database,
        sessions,
        parent_session_id="sess-parent",
        helper_task_id="task-exec-1",
        card=helper_card,
    )

    assert first is not None
    assert first.card.session_id == "sess-parent"
    assert first.card.server == "Company CRM"
    assert first.page.html == APP_HTML
    meta = first.card.tool_result["_meta"]
    assert isinstance(meta, dict)
    assert meta["source_helper"] == {
        "task_id": "task-exec-1",
        "kind": "executor",
        "card_id": helper_card.id,
        "read_only": True,
    }
    assert len(sessions.published) == 1
    assert sessions.published[0] == ("sess-parent", first)

    # Deduplicated by card_id: a second bubble call does nothing
    duplicate = bubble_helper_mcp_card(
        database,
        sessions,
        parent_session_id="sess-parent",
        helper_task_id="task-exec-1",
        card=helper_card,
    )
    assert duplicate is None
    assert len(sessions.published) == 1
    assert len(mcp_app_cards.of_session(database, "sess-parent")) == 1

    # Also works for knowledgeWork helper with a distinct card_id
    kw_card = _seed_card(
        database,
        session_id="sess-helper",
        tool_call_id="helper-call-2",
    )
    second = bubble_helper_mcp_card(
        database,
        sessions,
        parent_session_id="sess-parent",
        helper_task_id="task-kw-9",
        card={
            "id": kw_card.id,
            "connection_id": kw_card.connection_id,
            "server": kw_card.server,
            "tool": kw_card.tool,
            "page_id": kw_card.page_id,
            "tool_input": kw_card.tool_input,
            "tool_result": kw_card.tool_result,
            "helper_kind": "knowledgeWork",
            "now": clock.now + 2.0,
        },
    )
    assert second is not None
    second_meta = second.card.tool_result["_meta"]
    assert isinstance(second_meta, dict)
    assert second_meta["source_helper"] == {
        "task_id": "task-kw-9",
        "kind": "knowledgeWork",
        "card_id": kw_card.id,
        "read_only": True,
    }
    assert len(sessions.published) == 2
    assert len(mcp_app_cards.of_session(database, "sess-parent")) == 2


@pytest.mark.parametrize(
    ("extra_fields", "result_meta"),
    [
        ({"effect_kind": "change"}, {}),
        ({"effect_kind": "write"}, {}),
        ({"read_only": False}, {}),
        ({"writable": True}, {}),
        ({"effect": "mutate"}, {}),
        ({}, {"read_only": False}),
        ({}, {"effect": "change"}),
    ],
)
def test_bubble_helper_mcp_card_blocks_write_capable_cards(
    web_env: tuple[sqlite3.Connection, TestClient, FakeClock, str],
    extra_fields: dict[str, Any],
    result_meta: dict[str, Any],
) -> None:
    database, _, clock, _ = web_env
    sessions = FakeSessions()
    stored = _seed_card(
        database,
        session_id="sess-helper",
        tool_call_id="helper-write-call",
        tool_result={"content": [{"type": "text", "text": "updated"}], "_meta": result_meta},
    )
    card_payload: dict[str, Any] = {
        "id": stored.id,
        "connection_id": stored.connection_id,
        "server": stored.server,
        "tool": stored.tool,
        "page_id": stored.page_id,
        "tool_input": stored.tool_input,
        "tool_result": stored.tool_result,
        "now": clock.now,
        **extra_fields,
    }

    bubbled = bubble_helper_mcp_card(
        database,
        sessions,
        parent_session_id="sess-parent",
        helper_task_id="task-exec-write",
        card=card_payload,
    )

    assert bubbled is None
    assert sessions.published == []
    assert mcp_app_cards.of_session(database, "sess-parent") == []
