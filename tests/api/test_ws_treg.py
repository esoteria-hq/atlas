"""End-to-end Treg MCP connector tests over the engine WebSocket and OAuth callback."""

import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.apps import app_named
from atlas.integrations import mcp_apps
from atlas.integrations.providers import Provider, Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

_TREG_TOOLS: list[Json] = [
    {
        "name": "catalog_search",
        "description": "Search Treg's catalog of 4,300+ endpoints by job.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "catalog_get",
        "description": "Read parameters, live price and reliability for an endpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {"endpoint_id": {"type": "string"}},
            "required": ["endpoint_id"],
        },
    },
    {
        "name": "call",
        "description": "Invoke a catalog endpoint with a max_cost_usd ceiling.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "endpoint_id": {"type": "string"},
                "method": {"type": "string"},
                "query": {"type": "object"},
                "body": {"type": "object"},
                "headers": {"type": "object"},
                "max_cost_usd": {"type": "number"},
                "idempotency_key": {"type": "string"},
            },
            "required": ["endpoint_id"],
        },
    },
    {
        "name": "call_media",
        "description": "Invoke an audio-producing catalog endpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "endpoint_id": {"type": "string"},
                "body": {"type": "object"},
                "max_cost_usd": {"type": "number"},
                "idempotency_key": {"type": "string"},
            },
            "required": ["endpoint_id"],
        },
    },
    {
        "name": "call_result",
        "description": "List recent calls or read a stored call result.",
        "inputSchema": {
            "type": "object",
            "properties": {"call_id": {"type": "string"}, "limit": {"type": "integer"}},
        },
    },
    {
        "name": "balance",
        "description": "Read the active Treg team balance and holds.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "my_tools",
        "description": "List the team's own registered tools and keys.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "resources_list",
        "description": "List durable provider resources created by the team.",
        "inputSchema": {"type": "object", "properties": {"provider": {"type": "string"}}},
    },
    {
        "name": "feedback",
        "description": "Submit feedback to Treg.",
        "inputSchema": {"type": "object", "properties": {"message": {"type": "string"}}},
    },
    {
        "name": "review",
        "description": "Rate a call.",
        "inputSchema": {"type": "object", "properties": {"call_id": {"type": "string"}}},
    },
]


class FakeTregServer:
    def __init__(self) -> None:
        self.balance = 12.50
        self.requests: list[httpx.Request] = []
        self.tool_calls: list[tuple[str, Json]] = []
        self.next_call_reply: Json | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if oauth := self._handle_oauth(request, url):
            return oauth
        assert url == "https://treg.to/mcp/"
        assert request.headers["authorization"] == "Bearer treg-access-token"
        return self._handle_mcp(request)

    def _handle_oauth(self, request: httpx.Request, url: str) -> httpx.Response | None:
        if url in {
            "https://treg.to/.well-known/oauth-protected-resource/mcp/",
            "https://treg.to/.well-known/oauth-protected-resource/mcp",
            "https://treg.to/.well-known/oauth-protected-resource",
        }:
            return httpx.Response(
                200,
                json={
                    "resource": "https://treg.to/mcp/",
                    "authorization_servers": ["https://treg.to"],
                    "scopes_supported": ["treg:catalog", "treg:call", "treg:read"],
                },
            )
        if url == "https://treg.to/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://treg.to",
                    "authorization_endpoint": "https://treg.to/oauth/authorize",
                    "token_endpoint": "https://treg.to/oauth/token",
                    "registration_endpoint": "https://treg.to/oauth/register",
                    "revocation_endpoint": "https://treg.to/oauth/revoke",
                },
            )
        if url == "https://treg.to/oauth/register":
            body = json.loads(request.content.decode())
            assert body["token_endpoint_auth_method"] == "none"
            return httpx.Response(201, json={"client_id": "treg-dcr-client"})
        if url == "https://treg.to/oauth/token":
            form = dict(parse_qsl(request.content.decode()))
            assert form["client_id"] == "treg-dcr-client"
            assert form["resource"] == "https://treg.to/mcp/"
            return httpx.Response(
                200,
                json={
                    "access_token": "treg-access-token",
                    "refresh_token": "treg-refresh-token",
                    "expires_in": 3600,
                    "scope": "treg:catalog treg:call treg:read",
                },
            )
        return None

    def _handle_mcp(self, request: httpx.Request) -> httpx.Response:
        rpc_body = json.loads(request.content.decode())
        method = rpc_body.get("method")
        req_id = rpc_body.get("id")
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"Mcp-Session-Id": "treg-sess-1"},
                json={
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "treg", "version": "1.0"},
                    },
                },
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": req_id, "result": {"tools": _TREG_TOOLS}},
            )
        if method == "tools/call":
            params = rpc_body["params"]
            name = params["name"]
            args = dict(params.get("arguments") or {})
            self.tool_calls.append((name, args))
            structured = self._dispatch_tool(name, args)
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(structured)}],
                        "structuredContent": structured,
                    },
                },
            )
        raise AssertionError(f"Unexpected MCP method: {method}")

    def _dispatch_tool(self, name: str, args: Json) -> Json:
        if name == "balance":
            return {
                "team": "atlas-team",
                "team_name": "Atlas Team",
                "identity": "priya@acme.com",
                "balance_usd": self.balance,
                "balance_micro": int(round(self.balance * 1_000_000)),
                "holds_micro": 0,
            }
        if name == "catalog_search":
            return {
                "query": args["query"],
                "results": [
                    {
                        "id": "treg.reddit.subreddit.posts",
                        "cost_usd": 0.002,
                        "kind": "routed",
                    }
                ],
            }
        if name == "catalog_get":
            return {
                "endpoint": {"id": args["endpoint_id"], "method": "POST"},
                "usd_per_call": 0.002,
            }
        if name == "call_result":
            return {
                "team": "atlas-team",
                "result": {
                    "call_id": args.get("call_id", "call_7"),
                    "status": 200,
                    "body": {"ok": True},
                },
            }
        if name == "call":
            if self.next_call_reply is not None:
                reply, self.next_call_reply = self.next_call_reply, None
                return reply
            assert str(args.get("idempotency_key", "")).startswith("atlas-")
            assert args["endpoint_id"] == "treg.reddit.subreddit.posts"
            assert args["max_cost_usd"] == 0.05
            self.balance = round(self.balance - 0.002, 6)
            return {
                "call_id": "call_reddit_1",
                "status": 200,
                "endpoint_id": "treg.reddit.subreddit.posts",
                "cost_usd": 0.002,
                "body": {"output": {"posts": [{"title": "Atlas adds Treg"}]}},
            }
        raise AssertionError(f"Unexpected Treg tool call: {name} {args}")


@pytest.fixture
def treg_engine(
    fake_openai: FakeOpenAI,
) -> Iterator[tuple[Rpc, TestClient, FakeTregServer]]:
    server = FakeTregServer()
    entry = app_named("treg")
    assert entry is not None
    http = httpx.AsyncClient(transport=httpx.MockTransport(server.handle))
    providers = Providers(Provider(mcp_apps.oauth_app(entry), http))
    with (
        rep_client(create_app(openai=fake_openai.client(), providers=providers)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, server


def _connect(rpc: Rpc, browser: TestClient) -> Json:
    started = rpc.call("connection.start", {"provider": "treg"})
    url = str(started["url"])
    params = dict(parse_qsl(urlsplit(url).query))
    assert url.startswith("https://treg.to/oauth/authorize?")
    assert params["resource"] == "https://treg.to/mcp/"
    returned = browser.get(
        "/oauth/callback", params={"code": "treg-code", "state": params["state"]}
    )
    assert returned.status_code == 200
    [connection] = rpc.call("connection.list")["connections"]
    return connection


def test_treg_connects_over_mcp_oauth_and_lists_only_allowed_actions(
    treg_engine: tuple[Rpc, TestClient, FakeTregServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, _ = treg_engine
    connection = _connect(rpc, browser)

    assert (connection["provider"], connection["address"], connection["name"]) == (
        "treg",
        "priya@acme.com",
        "Atlas Team",
    )

    found, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"app": "treg", "query": "catalog search get call media balance result"},
    )
    actions = {a["action"]: a["runs"] for a in found["actions"]}
    assert actions["catalog_search"] == "at once"
    assert actions["catalog_get"] == "at once"
    assert actions["balance"] == "at once"
    assert actions["call_result"] == "at once"
    assert "credits" in actions["call"]
    assert "credits" in actions["call_media"]
    assert "feedback" not in actions
    assert "review" not in actions
    assert found["usage_guides"]["treg"] == "using-treg"


def test_treg_free_discovery_runs_and_blocked_or_unbounded_calls_refuse_before_card(
    treg_engine: tuple[Rpc, TestClient, FakeTregServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = treg_engine
    _connect(rpc, browser)

    searched, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "treg", "action": "catalog_search", "arguments": {"query": "reddit posts"}},
    )
    assert step["ok"] is True
    assert searched["response"]["results"][0]["id"] == "treg.reddit.subreddit.posts"

    before_calls = len(server.tool_calls)
    for bad_args in [
        {"endpoint_id": "slack.slack.message.send", "max_cost_usd": 0.05},
        {"endpoint_id": "treg.reddit.subreddit.posts", "method": "DELETE", "max_cost_usd": 0.05},
        {"endpoint_id": "treg.reddit.subreddit.posts", "max_cost_usd": 50.0},
        {"endpoint_id": "https://api.stripe.com/v1/charges", "max_cost_usd": 0.05},
    ]:
        refused, step = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "treg", "action": "call", "arguments": bad_args},
        )
        assert step["ok"] is False
        assert refused["error"]

    assert len(server.tool_calls) == before_calls


def test_treg_paid_call_proposes_spend_card_and_sends_idempotency_key_on_approve(
    treg_engine: tuple[Rpc, TestClient, FakeTregServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = treg_engine
    _connect(rpc, browser)

    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "treg",
                "action": "call",
                "arguments": {
                    "endpoint_id": "treg.reddit.subreddit.posts",
                    "method": "POST",
                    "body": {"subreddit": "python"},
                    "max_cost_usd": 0.05,
                },
            },
            call_id="treg-paid-1",
        )
    )
    fake_openai.reply("Waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Pull top r/python posts via Treg"))
    assert card["kind"] == "credits.spend"
    assert card["body"]["app_action"]["balance"] == 12.5
    assert not any(name == "call" for name, _ in server.tool_calls)

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)
    assert updates[-1]["body"]["app_action"]["outcome"]["balance"] == 12.498
    assert updates[-1]["body"]["app_action"]["outcome"]["credits_spent"] == 0.002
    [(_, call_args)] = [(n, a) for n, a in server.tool_calls if n == "call"]
    assert call_args["idempotency_key"].startswith("atlas-")


def test_treg_call_result_polls_and_insufficient_balance_surfaces_topup_link(
    treg_engine: tuple[Rpc, TestClient, FakeTregServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = treg_engine
    _connect(rpc, browser)

    polled, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "treg", "action": "call_result", "arguments": {"call_id": "call_7"}},
    )
    assert step["ok"] is True
    assert polled["response"]["result"]["body"] == {"ok": True}

    server.next_call_reply = {
        "error": "insufficient_balance",
        "whose_error": "treg",
        "status": 402,
    }
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "treg",
                "action": "call",
                "arguments": {
                    "endpoint_id": "treg.reddit.subreddit.posts",
                    "max_cost_usd": 0.05,
                },
            },
            call_id="treg-low-1",
        )
    )
    fake_openai.reply("Waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session_id, "Fetch posts with empty balance"))
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)
    assert updates[-1]["status"] == "failed"
    assert "treg.to" in updates[-1]["body"]["app_action"]["outcome"]["said"]


def test_ask_to_connect_offers_treg_when_not_connected(
    treg_engine: tuple[Rpc, TestClient, FakeTregServer], fake_openai: FakeOpenAI
) -> None:
    rpc, _, _ = treg_engine
    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "treg", "why": "to pull Reddit and YouTube data"},
            call_id="connect-treg-1",
        )
    )
    fake_openai.reply("Connect Treg to continue.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Pull Reddit posts and YouTube comments")
    [connect_card] = rpc.call("connect_card.list", {"session_id": session_id})["cards"]
    assert connect_card["connector"] == "treg"
    assert connect_card["name"] == "Treg"
