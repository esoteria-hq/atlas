"""End-to-end Monid REST API connector tests over the engine WebSocket and OAuth callback."""

import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.apps import app_named
from atlas.integrations import api_sign_ins
from atlas.integrations.providers import Provider, Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


class FakeMonidServer:
    def __init__(self, *, require_workspace_header: bool = True) -> None:
        self.require_workspace_header = require_workspace_header
        self.balance = 12.50
        self.requests: list[httpx.Request] = []
        self.next_run_response: tuple[int, Json] | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if oauth_reply := self._handle_oauth(request, url):
            return oauth_reply
        assert request.headers["authorization"] == "Bearer monid-access-token"
        ws_header = request.headers.get("x-workspace-id")
        if url == "https://api.monid.ai/v1/auth/workspaces":
            return httpx.Response(
                200,
                json={"workspaces": [{"workspaceId": "org_monid_1", "slug": "atlas-team"}]},
            )
        if url == "https://api.monid.ai/v1/auth/whoami":
            if self.require_workspace_header and ws_header != "org_monid_1":
                return httpx.Response(403, json={"code": 403, "message": "No workspace selected"})
            return httpx.Response(
                200,
                json={
                    "user": {"userId": "user_9", "username": "priya", "email": "priya@acme.com"},
                    "workspace": {
                        "workspaceId": "org_monid_1",
                        "name": "Atlas Team",
                        "slug": "atlas-team",
                    },
                    "credential": {"scopes": ["*"]},
                    "identities": [],
                    "identityProviders": [],
                },
            )
        if self.require_workspace_header:
            assert ws_header == "org_monid_1"
        return self._handle_api(request, url)

    def _handle_oauth(self, request: httpx.Request, url: str) -> httpx.Response | None:
        if url == "https://api.monid.ai/.well-known/oauth-protected-resource/v1":
            return httpx.Response(404)
        if url == "https://api.monid.ai/.well-known/oauth-protected-resource":
            return httpx.Response(
                200,
                json={
                    "resource": "https://api.monid.ai/v1",
                    "authorization_servers": ["https://clerk.app.monid.ai"],
                    "scopes_supported": [
                        "openid",
                        "profile",
                        "email",
                        "offline_access",
                        "user:org:read",
                    ],
                },
            )
        if url == "https://clerk.app.monid.ai/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://clerk.app.monid.ai",
                    "authorization_endpoint": "https://clerk.app.monid.ai/oauth/authorize",
                    "token_endpoint": "https://clerk.app.monid.ai/oauth/token",
                    "revocation_endpoint": "https://clerk.app.monid.ai/oauth/token/revoke",
                    "registration_endpoint": "https://api.monid.ai/oauth/register",
                },
            )
        if url == "https://api.monid.ai/oauth/register":
            body = json.loads(request.content.decode())
            assert body["token_endpoint_auth_method"] == "none"
            return httpx.Response(201, json={"client_id": "monid-dcr-client"})
        if url == "https://clerk.app.monid.ai/oauth/token":
            form = dict(parse_qsl(request.content.decode()))
            assert form["client_id"] == "monid-dcr-client"
            assert form["resource"] == "https://api.monid.ai/v1"
            return httpx.Response(
                200,
                json={
                    "access_token": "monid-access-token",
                    "refresh_token": "monid-refresh-token",
                    "expires_in": 3600,
                    "scope": "openid profile email offline_access user:org:read",
                },
            )
        return None

    def _handle_api(self, request: httpx.Request, url: str) -> httpx.Response:
        if url == "https://api.monid.ai/v1/wallet/balance":
            return httpx.Response(
                200,
                json={
                    "balance": {"value": self.balance, "currency": "USD"},
                    "held": {"value": 0.0, "currency": "USD"},
                    "topup": {"dashboard": "https://app.monid.ai/wallet"},
                },
            )
        if url == "https://api.monid.ai/v1/discover/endpoints":
            body = json.loads(request.content.decode())
            assert body["readonly"] is True
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "provider": "sft",
                            "endpoint": "/free/reddit/search",
                            "displayName": "Reddit Search",
                            "price": {
                                "type": "PER_CALL",
                                "amount": {"value": 0, "currency": "USD"},
                            },
                            "tags": ["free"],
                        }
                    ]
                },
            )
        if url == "https://api.monid.ai/v1/inspect":
            body = json.loads(request.content.decode())
            return httpx.Response(
                200,
                json={
                    "provider": body["provider"],
                    "endpoint": body["endpoint"],
                    "price": {"type": "PER_CALL", "amount": {"value": 0, "currency": "USD"}},
                    "tags": ["free"],
                    "inputSchema": {
                        "type": "object",
                        "properties": {"queryParams": {"type": "object"}},
                    },
                },
            )
        if url == "https://api.monid.ai/v1/run":
            return self._handle_run(request)
        if url == "https://api.monid.ai/v1/runs/run_async_7":
            return httpx.Response(
                200,
                json={"runId": "run_async_7", "status": "COMPLETED", "output": {"ok": True}},
            )
        if url == "https://api.monid.ai/v1/runs/run_async_7/stop":
            return httpx.Response(200, json={"runId": "run_async_7", "status": "STOPPING"})
        raise AssertionError(f"Unexpected Monid request: {request.method} {url}")

    def _handle_run(self, request: httpx.Request) -> httpx.Response:
        if self.next_run_response is not None:
            status, payload = self.next_run_response
            self.next_run_response = None
            return httpx.Response(status, json=payload)
        body = json.loads(request.content.decode())
        if body["provider"] == "sft" and body["endpoint"] == "/free/reddit/search":
            assert body["maxCost"] == 0
            return httpx.Response(
                200,
                json={
                    "runId": "run_free_1",
                    "status": "COMPLETED",
                    "output": {"posts": [{"title": "Atlas launches Monid", "score": 142}]},
                },
            )
        if body["provider"] == "scrapecreators" and body["endpoint"] == "/reddit/post":
            assert request.headers.get("idempotency-key", "").startswith("atlas-")
            assert body["maxCost"] == 0.02
            self.balance = round(self.balance - 0.00188, 5)
            return httpx.Response(
                200,
                json={
                    "runId": "run_paid_1",
                    "status": "COMPLETED",
                    "output": {"post": {"id": "t3_abc", "title": "Deep thread"}},
                },
            )
        raise AssertionError(f"Unexpected run body: {body}")


@pytest.fixture
def monid_engine(
    fake_openai: FakeOpenAI,
) -> Iterator[tuple[Rpc, TestClient, FakeMonidServer]]:
    server = FakeMonidServer()
    entry = app_named("monid")
    assert entry is not None
    http = httpx.AsyncClient(transport=httpx.MockTransport(server.handle))
    providers = Providers(Provider(api_sign_ins.oauth_app(entry), http))
    with (
        rep_client(create_app(openai=fake_openai.client(), providers=providers)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, server


def _connect(rpc: Rpc, browser: TestClient) -> Json:
    started = rpc.call("connection.start", {"provider": "monid"})
    url = str(started["url"])
    params = dict(parse_qsl(urlsplit(url).query))
    assert url.startswith("https://clerk.app.monid.ai/oauth/authorize?")
    assert params["resource"] == "https://api.monid.ai/v1"
    page = browser.get(
        "/oauth/callback", params={"code": "monid-auth-code", "state": params["state"]}
    )
    assert page.status_code == 200
    assert "priya@acme.com in Atlas Team is connected" in page.text
    [connection] = rpc.call("connection.list")["connections"]
    return connection


def test_monid_oauth_dcr_binds_workspace_and_discovers_using_monid_guide(
    monid_engine: tuple[Rpc, TestClient, FakeMonidServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, _ = monid_engine
    connection = _connect(rpc, browser)

    assert (connection["provider"], connection["address"], connection["name"]) == (
        "monid",
        "priya@acme.com",
        "priya",
    )
    assert connection["settings"]["workspace_id"] == "org_monid_1"

    found, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"app": "monid", "query": "discover inspect reddit youtube free paid"},
    )
    actions = {a["action"]: a["runs"] for a in found["actions"]}
    assert actions["discover"] == "at once"
    assert actions["inspect"] == "at once"
    assert actions["run_free"] == "at once"
    assert "credits" in actions["run_paid"]
    assert found["usage_guides"]["monid"] == "using-monid"


def test_monid_discover_and_run_free_pin_readonly_and_max_cost_zero(
    monid_engine: tuple[Rpc, TestClient, FakeMonidServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = monid_engine
    _connect(rpc, browser)

    discovered, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "monid", "action": "discover", "arguments": {"q": "reddit posts"}},
    )
    assert discovered["response"]["items"][0]["provider"] == "sft"

    free_result, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "monid",
            "action": "run_free",
            "arguments": {
                "provider": "sft",
                "endpoint": "free/reddit/search",
                "input": {"queryParams": {"q": "atlas"}},
            },
        },
    )
    assert step["ok"] is True
    assert free_result["response"]["output"]["posts"][0]["title"] == "Atlas launches Monid"
    run_reqs = [r for r in server.requests if str(r.url) == "https://api.monid.ai/v1/run"]
    assert len(run_reqs) == 1
    assert json.loads(run_reqs[0].content.decode())["maxCost"] == 0


def test_monid_run_free_blocks_paid_and_provisioning_endpoints_before_network(
    monid_engine: tuple[Rpc, TestClient, FakeMonidServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = monid_engine
    _connect(rpc, browser)
    before = len(server.requests)

    refused, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "monid",
            "action": "run_free",
            "arguments": {"provider": "tinyfish", "endpoint": "/browser-sessions/provision"},
        },
    )
    assert step["ok"] is False
    assert "allowlist" in refused["error"]
    assert len(server.requests) == before

    blocked_paid, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "monid",
            "action": "run_paid",
            "arguments": {"provider": "lob", "endpoint": "/postcards", "maxCost": 1.5},
        },
    )
    assert step["ok"] is False
    assert "side effects" in blocked_paid["error"]
    assert len(server.requests) == before


def test_monid_run_paid_proposes_spend_card_with_balance_and_sends_idempotency_key(
    monid_engine: tuple[Rpc, TestClient, FakeMonidServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = monid_engine
    _connect(rpc, browser)

    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "monid",
                "action": "run_paid",
                "arguments": {
                    "provider": "scrapecreators",
                    "endpoint": "/reddit/post",
                    "maxCost": 0.02,
                    "input": {"queryParams": {"url": "https://reddit.com/r/python/comments/abc"}},
                },
            },
            call_id="call-paid-1",
        )
    )
    fake_openai.reply("Waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Fetch that Reddit post with ScrapeCreators via Monid"))
    assert card["kind"] == "credits.spend"
    assert card["body"]["app_action"]["balance"] == 12.5
    assert not any(str(r.url) == "https://api.monid.ai/v1/run" for r in server.requests)

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)
    assert updates[-1]["body"]["app_action"]["outcome"]["balance"] == 12.49812
    [paid_req] = [r for r in server.requests if str(r.url) == "https://api.monid.ai/v1/run"]
    assert paid_req.headers["idempotency-key"].startswith("atlas-")


def test_monid_handles_async_poll_stop_and_wallet_402(
    monid_engine: tuple[Rpc, TestClient, FakeMonidServer], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, server = monid_engine
    _connect(rpc, browser)

    polled, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "monid", "action": "get_run", "arguments": {"runId": "run_async_7"}},
    )
    assert step["ok"] is True
    assert polled["response"]["output"] == {"ok": True}

    stopped, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "monid", "action": "stop_run", "arguments": {"runId": "run_async_7"}},
    )
    assert step["ok"] is True
    assert stopped["response"]["status"] == "STOPPING"

    server.next_run_response = (
        402,
        {"code": 402, "errorCode": "WALLET_INSUFFICIENT_FUNDS", "message": "Balance is $0"},
    )
    insufficient, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "monid",
            "action": "run_free",
            "arguments": {"provider": "sft", "endpoint": "/free/reddit/search"},
        },
    )
    assert step["ok"] is False
    assert "app.monid.ai/wallet" in insufficient["error"]
