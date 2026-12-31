"""Notion connects through public OAuth and is used only when the user asks."""

import base64
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import read_private
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI


class Notion:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.workspace = "workspace-one"
        self.owner = "rep-one"
        self.expired = False
        self.refreshed = False
        self.refuse_refresh = False
        self.busy = False
        self.failure: int | None = None
        self.titled = True
        self.title_parts: list[dict[str, Any]] = [{"plain_text": "Acme account plan"}]

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        if request.url.path == "/v1/oauth/token":
            if body["grant_type"] == "refresh_token":
                if self.refuse_refresh:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                self.refreshed = True
            return httpx.Response(
                200,
                json={
                    "access_token": "fresh" if self.refreshed else "access",
                    "refresh_token": "refresh-two" if self.refreshed else "refresh-one",
                    "workspace_id": self.workspace,
                    "workspace_name": "Acme",
                    "bot_id": "bot-one",
                    "owner": {
                        "type": "user",
                        "user": {
                            "id": self.owner,
                            "name": "Priya",
                            "person": {"email": "priya@acme.com"},
                        },
                    },
                },
            )
        if request.url.path == "/v1/oauth/revoke":
            return httpx.Response(200, json={})
        if self.failure is not None:
            return httpx.Response(self.failure, json={"code": "internal_server_error"})
        if request.url.path.endswith("/children"):
            return httpx.Response(200, json={"results": [], "has_more": False, "next_cursor": None})
        if request.url.path.endswith("/query"):
            return httpx.Response(
                200, json={"results": [], "request_status": {"type": "incomplete"}}
            )
        if self.expired and request.headers.get("authorization") == "Bearer access":
            return httpx.Response(401, json={"code": "unauthorized"})
        if self.busy:
            self.busy = False
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"code": "rate_limited"})
        if request.url.path == "/v1/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "object": "page",
                            "id": "11111111-1111-1111-1111-111111111111",
                            "url": "https://notion.so/pilot",
                            "properties": {
                                "title": {"type": "title", "title": [{"plain_text": "Pilot"}]}
                            },
                        }
                    ],
                    "has_more": True,
                    "next_cursor": "next",
                },
            )
        if request.url.path == "/v1/pages":
            return httpx.Response(
                200,
                json={"id": "22222222-2222-2222-2222-222222222222", "url": "https://notion.so/new"},
            )
        if request.method == "GET" and request.url.path == f"/v1/pages/{PAGE}" and self.titled:
            return httpx.Response(
                200,
                json={
                    "object": "page",
                    "id": PAGE,
                    "properties": {"Name": {"type": "title", "title": self.title_parts}},
                },
            )
        if request.url.path.endswith("/markdown"):
            return httpx.Response(
                200,
                json={
                    "markdown": "# Pilot\n\nNovember",
                    "truncated": False,
                    "unknown_block_ids": [],
                },
            )
        return httpx.Response(404, json={"code": "object_not_found"})


@pytest.fixture
def notion() -> Notion:
    return Notion()


@pytest.fixture
def client(notion: Notion, fake_openai: FakeOpenAI) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(notion.answer))
    app = OAuthApp(
        "notion",
        "Notion",
        "client",
        "secret",
        "https://api.notion.com/v1/oauth/authorize",
        "https://api.notion.com/v1/oauth/token",
        ("Notion",),
    )
    with rep_client(
        create_app(
            openai=fake_openai.client(),
            providers=Providers(Provider(app, http)),
            learn_your_voice=False,
        )
    ) as client:
        yield client


def connect(rpc: Rpc, browser: TestClient) -> str:
    url: str = rpc.call("connection.start", {"provider": "notion"})["url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    assert (
        browser.get("/oauth/callback", params={"state": state, "code": "code"}).status_code == 200
    )
    return rpc.call("connection.list")["connections"][-1]["id"]


def test_connect_notion_uses_its_page_picker_and_keeps_secrets_off_the_wire(
    rpc: Rpc, browser: TestClient, notion: Notion, isolated_home: Path
) -> None:
    url: str = rpc.call("connection.start", {"provider": "notion"})["url"]
    query = parse_qs(urlsplit(url).query)
    assert url.startswith("https://api.notion.com/v1/oauth/authorize?")
    assert query["owner"] == ["user"]
    assert "code_challenge" not in query
    assert "scope" not in query
    state = query["state"][0]
    browser.get("/oauth/callback", params={"state": state, "code": "code"})
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["workspace"] == {"id": "workspace-one", "name": "Acme", "address": ""}
    assert connection["products"] == ["Notion"]
    assert "access" not in json.dumps(connection)
    [exchange] = notion.requests
    assert (
        exchange.headers["authorization"] == "Basic " + base64.b64encode(b"client:secret").decode()
    )
    assert json.loads(exchange.content) == {
        "grant_type": "authorization_code",
        "code": "code",
        "redirect_uri": "http://testserver/oauth/callback",
    }
    token_file = isolated_home / "credentials" / f"{connection['id']}.json"
    assert token_file.stat().st_mode & 0o777 == 0o600
    assert read_private(token_file)["refresh_token"] == "refresh-one"
    browser.get("/oauth/callback", params={"state": state, "code": "code"})
    assert len(notion.requests) == 1


def test_title_search_is_on_demand_and_returns_a_cursor(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI
) -> None:
    connection = connect(rpc, browser)
    assert len(notion.requests) == 1
    result = run_tool(
        fake_openai,
        rpc,
        "SearchNotion",
        {"connection": connection, "query": "Pilot", "cursor": "earlier"},
    )
    assert result["items"][0]["title"] == "Pilot"
    assert result["next_cursor"] == "next"
    search = notion.requests[-1]
    assert search.headers["Notion-Version"] == "2026-03-11"
    assert json.loads(search.content) == {
        "query": "Pilot",
        "page_size": 20,
        "start_cursor": "earlier",
    }


PAGE = "11111111-1111-1111-1111-111111111111"


def test_read_create_append_and_targeted_edit_use_only_requested_pages(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    read = run_tool(fake_openai, rpc, "ReadNotionPage", {"connection": account, "page_id": PAGE})
    assert read["markdown"] == "# Pilot\n\nNovember"
    assert read["truncated"] is False
    made = run_tool(
        fake_openai,
        rpc,
        "CreateNotionPage",
        {
            "connection": account,
            "parent_id": PAGE,
            "title": "Meeting",
            "markdown": "## Agenda\n\nPilot",
        },
    )
    assert made["id"] == "22222222-2222-2222-2222-222222222222"
    assert json.loads(notion.requests[-1].content)["markdown"] == "## Agenda\n\nPilot"
    assert json.loads(notion.requests[-1].content)["parent"]["page_id"] == PAGE
    appended = run_tool(
        fake_openai,
        rpc,
        "AppendNotionPage",
        {"connection": account, "page_id": PAGE, "markdown": "\nNext call Friday"},
    )
    assert "error" not in appended
    assert json.loads(notion.requests[-1].content) == {
        "type": "insert_content",
        "insert_content": {"content": "\nNext call Friday", "position": {"type": "end"}},
    }
    changed = run_tool(
        fake_openai,
        rpc,
        "EditNotionPage",
        {"connection": account, "page_id": PAGE, "old_text": "November", "new_text": "December"},
    )
    assert "error" not in changed
    assert json.loads(notion.requests[-1].content) == {
        "type": "update_content",
        "update_content": {"content_updates": [{"old_str": "November", "new_str": "December"}]},
    }


def test_reconnecting_the_same_person_is_stable_and_workspaces_stay_separate(
    rpc: Rpc, browser: TestClient, notion: Notion
) -> None:
    first = connect(rpc, browser)
    assert connect(rpc, browser) == first
    notion.workspace = "workspace-two"
    second = connect(rpc, browser)
    assert second != first
    assert len(rpc.call("connection.list")["connections"]) == 2


def test_a_refused_access_token_rotates_the_pair_and_failed_refresh_requires_reconnect(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    account = connect(rpc, browser)
    notion.expired = True
    found = run_tool(fake_openai, rpc, "SearchNotion", {"connection": account, "query": "Pilot"})
    assert found["items"][0]["title"] == "Pilot"
    stored = read_private(isolated_home / "credentials" / f"{account}.json")
    assert (stored["access_token"], stored["refresh_token"]) == ("fresh", "refresh-two")
    notion.requests.clear()
    notion.refreshed = False
    notion.expired = False
    account = connect(rpc, browser)
    notion.expired = True
    notion.refuse_refresh = True
    refused = run_tool(fake_openai, rpc, "SearchNotion", {"connection": account, "query": "Pilot"})
    assert "needs reconnecting" in refused["error"]
    assert rpc.call("connection.list")["connections"][0]["state"] == "needs_reconnect"


def test_removal_revokes_notion_and_forgets_its_credentials(
    rpc: Rpc, browser: TestClient, notion: Notion, isolated_home: Path
) -> None:
    account = connect(rpc, browser)
    rpc.call("connection.remove", {"connection_id": account})
    revoke = notion.requests[-1]
    assert revoke.url.path == "/v1/oauth/revoke"
    assert json.loads(revoke.content) == {"token": "access"}
    assert revoke.headers["authorization"].startswith("Basic ")
    assert not (isolated_home / "credentials" / f"{account}.json").exists()
    assert rpc.call("connection.list")["connections"] == []


def test_block_pagination_and_data_source_queries_preserve_incomplete_results(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    result = run_tool(
        fake_openai,
        rpc,
        "ListNotionBlocks",
        {"connection": account, "block_id": PAGE, "cursor": "cursor with & characters"},
    )
    assert result["has_more"] is False
    assert notion.requests[-1].url.params["start_cursor"] == "cursor with & characters"
    result = run_tool(
        fake_openai,
        rpc,
        "FindNotionRows",
        {
            "connection": account,
            "data_source_id": PAGE,
            "filter": {"property": "Status", "select": {"equals": "Pilot"}},
            "start_cursor": "next",
            "limit": 10,
        },
    )
    assert result["request_status"]["type"] == "incomplete"
    assert json.loads(notion.requests[-1].content)["page_size"] == 10
    assert notion.requests[-1].url.path == f"/v1/data_sources/{PAGE}/query"


def test_failed_writes_are_unconfirmed_and_never_retried(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    notion.failure = 503
    before = len(notion.requests)
    result = run_tool(
        fake_openai,
        rpc,
        "AppendNotionPage",
        {"connection": account, "page_id": PAGE, "markdown": "Friday"},
    )
    assert "Check Notion before retrying" in result["error"]
    assert len(notion.requests) == before + 1
    result = run_tool(
        fake_openai,
        rpc,
        "ReadNotionPage",
        {"connection": account, "page_id": "https://another-host.com/secret"},
    )
    assert "UUID" in result["error"]
    assert len(notion.requests) == before + 1


@pytest.mark.parametrize("titled", [True, False], ids=["looked up", "lookup failed"])
def test_a_reviewed_notion_page_reads_by_its_title_looked_up_once(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI, titled: bool
) -> None:
    from tests.api.test_ws_approvals import card_of
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    rpc.call(
        "permission_levels.set",
        {"connection_id": account, "action": "AppendNotionPage", "level": "needs_approval"},
    )
    notion.titled = titled
    fake_openai.reply(
        ToolCall(
            "AppendNotionPage",
            {"connection": account, "page_id": PAGE, "markdown": "Friday"},
        )
    )
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Add Friday to the Acme plan"))
    page = "Acme account plan" if titled else PAGE
    assert {"label": "Page", "value": page, "before": None} in card["body"]["tool_action"]["lines"]


def test_notion_title_ignores_rich_text_segments_without_plain_text_or_content(
    rpc: Rpc, browser: TestClient, notion: Notion, fake_openai: FakeOpenAI
) -> None:
    from tests.api.test_ws_approvals import card_of
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    rpc.call(
        "permission_levels.set",
        {"connection_id": account, "action": "AppendNotionPage", "level": "needs_approval"},
    )
    notion.title_parts = [{"type": "mention", "plain_text": ""}, {"type": "equation"}]
    fake_openai.reply(
        ToolCall(
            "AppendNotionPage",
            {"connection": account, "page_id": PAGE, "markdown": "Friday"},
        )
    )
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Add Friday to the page"))
    assert {"label": "Page", "value": PAGE, "before": None} in card["body"]["tool_action"]["lines"]
