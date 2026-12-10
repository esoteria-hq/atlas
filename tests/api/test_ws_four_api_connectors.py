"""The four API connectors through the engine socket, with independent vendor HTTP examples."""

import asyncio
import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from atlas.tools.tool_context import ActionContext, CatalogContext, RunContext, ServiceContext
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


class FourApis:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.token_domain = "https://www.zohoapis.eu"
        self.responses: dict[tuple[str, str], tuple[int, Json]] = {}

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if reply := self.responses.get((request.method, str(request.url))):
            status, body = reply
            return httpx.Response(status, json=body)
        if request.url == "https://accounts.zoho.eu/oauth/v2/token":
            form = dict(parse_qsl(request.content.decode()))
            assert form["client_secret"] == "test-secret"
            if form["grant_type"] == "refresh_token":
                assert form["refresh_token"] == "zoho-refresh"
                self.responses.pop(
                    ("GET", "https://www.zohoapis.eu/crm/v8/users?type=CurrentUser"), None
                )
                self.responses.pop(("GET", "https://desk.zoho.eu/api/v1/myinfo"), None)
                return httpx.Response(200, json={"access_token": "zoho-access", "expires_in": 3600})
            return httpx.Response(
                200,
                json={
                    "access_token": "zoho-access",
                    "refresh_token": "zoho-refresh",
                    "expires_in": 3600,
                    "api_domain": self.token_domain,
                    "scope": "ZohoCRM.users.READ,ZohoCRM.org.READ,ZohoCRM.modules.READ",
                },
            )
        if request.url == "https://accounts.zoho.eu/oauth/v2/token/revoke":
            assert dict(parse_qsl(request.content.decode())) == {"token": "zoho-refresh"}
            return httpx.Response(200, json={"status": "success"})
        if request.url == "https://www.zohoapis.eu/crm/v8/users?type=CurrentUser":
            assert request.headers["authorization"] == "Zoho-oauthtoken zoho-access"
            return httpx.Response(
                200,
                json={
                    "users": [{"id": "501", "email": "priya@acme.com", "full_name": "Priya Rao"}]
                },
            )
        if request.url == "https://www.zohoapis.eu/crm/v8/org":
            return httpx.Response(200, json={"org": [{"id": "7001", "company_name": "Acme"}]})
        if request.url == "https://desk.zoho.eu/api/v1/myinfo":
            assert request.headers["authorization"] == "Zoho-oauthtoken zoho-access"
            assert request.headers["orgid"] == "7001"
            return httpx.Response(
                200,
                json={
                    "id": "501",
                    "emailId": "priya@acme.com",
                    "firstName": "Priya",
                    "lastName": "Rao",
                },
            )
        if request.url == "https://desk.zoho.eu/api/v1/organizations/7001":
            assert request.headers["orgid"] == "7001"
            return httpx.Response(200, json={"id": "7001", "companyName": "Acme"})
        if request.url == "https://api.firecrawl.dev/v2/team/credit-usage":
            assert request.headers["authorization"] == "Bearer fc-example-key"
            return httpx.Response(200, json={"success": True, "data": {"remainingCredits": 120}})
        if request.url == "https://api.eu.mailgun.net/v4/domains/mg.acme.com":
            assert request.headers["authorization"] == "Basic YXBpOm1haWxndW4tZXhhbXBsZS1rZXk="
            return httpx.Response(200, json={"domain": {"name": "mg.acme.com", "state": "active"}})
        if request.url == "https://api.eu.mailgun.net/v3/mg.acme.com/messages":
            assert request.headers["content-type"].startswith("multipart/form-data; boundary=")
            assert b'name="to"\r\n\r\npriya@acme.com' in request.content
            assert b'name="text"\r\n\r\nHello Priya' in request.content
            return httpx.Response(
                200, json={"id": "<message-42@mg.acme.com>", "message": "Queued. Thank you."}
            )
        raise AssertionError(f"Unexpected vendor request: {request.method} {request.url}")


def four_providers(vendor: FourApis) -> Providers:
    http = httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer))
    return Providers(
        *(
            Provider(
                OAuthApp(
                    provider=p,
                    name=p,
                    client_id="test-client",
                    client_secret="test-secret",
                    authorize_url="",
                    token_url="",
                    scopes=(),
                ),
                http,
            )
            for p in ("firecrawl", "mailgun", "zoho_crm", "zoho_desk")
        )
    )


@pytest.fixture
def four_api_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient, FourApis]]:
    vendor = FourApis()
    providers = four_providers(vendor)
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=providers, run_briefs=False, restart_within=0
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def test_firecrawl_key_connects_and_discovers_its_internal_guide(
    four_api_engine: tuple[Rpc, TestClient, FourApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = four_api_engine
    tiles = {t["id"]: t for t in rpc.call("connector.list")["connectors"]}
    assert (tiles["firecrawl"]["name"], tiles["firecrawl"]["connects_by"]) == ("Firecrawl", "key")
    connected = rpc.call(
        "connection.add_key", {"connector": "firecrawl", "key": "fc-example-key", "settings": {}}
    )
    assert connected["refused"] is None
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "firecrawl", "query": "credit usage"}
    )
    assert result["usage_guides"]["firecrawl"] == "using-firecrawl"
    assert any(a["action"] == "get_credit_usage" for a in result["actions"])
    read, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "firecrawl", "action": "get_credit_usage"}
    )
    assert read["response"]["data"]["remainingCredits"] == 120
    assert len(vendor.requests) == 2


def test_zoho_crm_uses_regional_oauth_offline_scopes_and_verified_identity(
    four_api_engine: tuple[Rpc, TestClient, FourApis], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, _ = four_api_engine
    started = rpc.call("connection.start", {"provider": "zoho_crm", "settings": {"region": "eu"}})
    url: str = started["url"]
    asked = dict(parse_qsl(urlsplit(url).query))
    assert url.startswith("https://accounts.zoho.eu/oauth/v2/auth?")
    assert (asked["access_type"], asked["prompt"]) == ("offline", "consent")
    assert "ZohoCRM.modules.leads.READ" in asked["scope"].split(",")
    assert "ZohoCRM.modules.DELETE" not in asked["scope"]
    page = browser.get("/oauth/callback", params={"code": "one-time-code", "state": asked["state"]})
    assert "priya@acme.com in Zoho CRM (Acme) is connected" in page.text
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"]) == ("zoho_crm", "priya@acme.com")
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "zoho_crm", "query": "leads"}
    )
    assert result["usage_guides"]["zoho_crm"] == "using-zoho-crm"


def test_zoho_desk_binds_the_verified_portal_to_its_current_agent(
    four_api_engine: tuple[Rpc, TestClient, FourApis], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, vendor = four_api_engine
    vendor.token_domain = "https://desk.zoho.eu"
    started = rpc.call(
        "connection.start",
        {"provider": "zoho_desk", "settings": {"region": "eu", "organization": "7001"}},
    )
    state = dict(parse_qsl(urlsplit(str(started["url"])).query))["state"]
    page = browser.get("/oauth/callback", params={"code": "desk-code", "state": state})
    assert "priya@acme.com is connected" in page.text
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["settings"] == {"region": "eu", "organization": "7001"}
    found, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "zoho_desk", "query": "tickets threads"}
    )
    assert found["usage_guides"]["zoho_desk"] == "using-zoho-desk"


def test_mailgun_sends_the_reviewed_message_as_multipart_and_returns_queued_status(
    four_api_engine: tuple[Rpc, TestClient, FourApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = four_api_engine
    rpc.call(
        "connection.add_key",
        {
            "connector": "mailgun",
            "key": "mailgun-example-key",
            "settings": {"region": "eu", "domain": "mg.acme.com"},
        },
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "mailgun",
            "action": "send_message",
            "arguments": {
                "from": "Atlas <sales@mg.acme.com>",
                "to": ["priya@acme.com"],
                "subject": "Hello",
                "text": "Hello Priya",
            },
        },
    )
    assert result["response"]["message"] == "Queued. Thank you."
    assert len(vendor.requests) == 2


def test_mailgun_verifies_the_selected_regional_domain_and_binds_calls_to_it(
    four_api_engine: tuple[Rpc, TestClient, FourApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = four_api_engine
    connected = rpc.call(
        "connection.add_key",
        {
            "connector": "mailgun",
            "key": "mailgun-example-key",
            "settings": {"region": "eu", "domain": "mg.acme.com"},
        },
    )
    assert connected["refused"] is None
    read, _ = run_tool(fake_openai, rpc, "RunAppAction", {"app": "mailgun", "action": "get_domain"})
    assert read["response"]["domain"]["name"] == "mg.acme.com"
    refused, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "mailgun",
            "action": "get_domain",
            "arguments": {"name": "other.example"},
        },
    )
    assert "error" in refused
    assert len(vendor.requests) == 2


def test_firecrawl_failure_inside_http_success_is_not_reported_as_done(
    four_api_engine: tuple[Rpc, TestClient, FourApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = four_api_engine
    rpc.call(
        "connection.add_key", {"connector": "firecrawl", "key": "fc-example-key", "settings": {}}
    )
    vendor.responses[("GET", "https://api.firecrawl.dev/v2/crawl/job-42")] = (
        200,
        {"success": False, "error": "The job failed to crawl the requested site."},
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "firecrawl",
            "action": "get_crawl",
            "arguments": {"id": "job-42"},
        },
    )
    assert "job failed" in result["error"]
    assert len(vendor.requests) == 2


def test_mailgun_refuses_a_key_check_that_names_a_different_domain(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
) -> None:
    rpc, _, vendor = four_api_engine
    vendor.responses[("GET", "https://api.eu.mailgun.net/v4/domains/mg.acme.com")] = (
        200,
        {"domain": {"name": "another.example"}},
    )
    result = rpc.call(
        "connection.add_key",
        {
            "connector": "mailgun",
            "key": "mailgun-example-key",
            "settings": {"region": "eu", "domain": "mg.acme.com"},
        },
    )
    assert result["connection"] is None
    assert "domain" in result["refused"].lower()
    assert rpc.call("connection.list")["connections"] == []


def test_mailgun_identity_settings_cannot_be_changed_after_verification(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
) -> None:
    rpc, _, vendor = four_api_engine
    result = rpc.call(
        "connection.add_key",
        {
            "connector": "mailgun",
            "key": "mailgun-example-key",
            "settings": {"region": "eu", "domain": "mg.acme.com"},
        },
    )
    with pytest.raises(RpcError, match="identifies this account"):
        rpc.call(
            "connection.update",
            {"connection_id": result["connection"]["id"], "settings": {"region": "us"}},
        )
    assert len(vendor.requests) == 1


@pytest.mark.parametrize(
    "domain",
    [
        "https://evil.example",
        "https://www.zohoapis.eu.evil.example",
        "https://www.zohoapis.com",
        "https://www.zohoapis.eu/other",
    ],
)
def test_zoho_never_connects_or_sends_a_token_to_an_unselected_domain(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    domain: str,
) -> None:
    rpc, browser, vendor = four_api_engine
    vendor.token_domain = domain
    started = rpc.call("connection.start", {"provider": "zoho_crm", "settings": {"region": "eu"}})
    state = dict(parse_qsl(urlsplit(str(started["url"])).query))["state"]
    page = browser.get("/oauth/callback", params={"code": "regional-code", "state": state})
    assert "Not connected" in page.text
    assert rpc.call("connection.list")["connections"] == []
    assert len(vendor.requests) == 1


def connect_zoho(rpc: Rpc, browser: TestClient, vendor: FourApis, provider: str) -> None:
    vendor.token_domain = (
        "https://desk.zoho.eu" if provider == "zoho_desk" else "https://www.zohoapis.eu"
    )
    settings = {"region": "eu"}
    if provider == "zoho_desk":
        settings["organization"] = "7001"
    started = rpc.call("connection.start", {"provider": provider, "settings": settings})
    state = dict(parse_qsl(urlsplit(str(started["url"])).query))["state"]
    page = browser.get("/oauth/callback", params={"code": "fixture-code", "state": state})
    assert "is connected" in page.text


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
def test_four_apis_share_discovery_execution_and_account_restrictions_on_general_surfaces(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    toolset: str,
) -> None:
    rpc, browser, vendor = four_api_engine
    for provider, key, settings in [
        ("firecrawl", "fc-example-key", {}),
        ("mailgun", "mailgun-example-key", {"region": "eu", "domain": "mg.acme.com"}),
    ]:
        rpc.call("connection.add_key", {"connector": provider, "key": key, "settings": settings})
    for provider in ("zoho_crm", "zoho_desk"):
        connect_zoho(rpc, browser, vendor, provider)
    connections = {c["provider"]: c["id"] for c in rpc.call("connection.list")["connections"]}
    tools, catalog = assemble_tools(toolset)
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        for provider, action, arguments in [
            ("firecrawl", "get_credit_usage", {}),
            ("mailgun", "get_domain", {}),
            ("zoho_crm", "get_current_user", {"type": "CurrentUser"}),
            ("zoho_desk", "get_current_agent", {}),
        ]:
            context = ToolContext(
                "four-connectors",
                MemoryStore(),
                database,
                services=ServiceContext(providers=four_providers(vendor)),
                run_state=RunContext(trigger="compose" if toolset == "compose" else "chat"),
                catalog=CatalogContext(offered=offered, tool_catalog=catalog),
                action=ActionContext(provider_connection_ids=frozenset({connections[provider]})),
            )
            found = asyncio.run(
                dispatch(
                    "SearchAppActions",
                    json.dumps({"app": provider, "query": action}),
                    context,
                    offered=offered,
                )
            )
            guide = json.loads(found.output)["usage_guides"][provider]
            loaded = asyncio.run(
                dispatch("Skill", json.dumps({"name": guide}), context, offered=offered)
            )
            assert loaded.ok
            before = len(vendor.requests)
            read = asyncio.run(
                dispatch(
                    "RunAppAction",
                    json.dumps({"app": provider, "action": action, "arguments": arguments}),
                    context,
                    offered=offered,
                )
            )
            assert read.ok and "response" in json.loads(read.output), read.output
            assert len(vendor.requests) == before + 1
            wrong = "mailgun" if provider != "mailgun" else "firecrawl"
            refused = asyncio.run(
                dispatch(
                    "RunAppAction",
                    json.dumps(
                        {
                            "app": wrong,
                            "action": "get_domain" if wrong == "mailgun" else "get_credit_usage",
                        }
                    ),
                    context,
                    offered=offered,
                )
            )
            assert not refused.ok
            assert len(vendor.requests) == before + 1


def test_disabled_api_tool_cannot_be_enabled_by_loading_a_guide(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
) -> None:
    _, _, vendor = four_api_engine
    tools, catalog = assemble_tools("child", {"Skill"})
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        context = ToolContext(
            "disabled-api",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=offered, tool_catalog=catalog),
        )
        loaded = asyncio.run(
            dispatch("Skill", '{"name":"using-mailgun"}', context, offered=offered)
        )
        assert loaded.ok
        refused = asyncio.run(
            dispatch(
                "RunAppAction",
                '{"app":"mailgun","action":"send_message"}',
                context,
                offered=offered,
            )
        )
        assert not refused.ok
        assert "does not exist" in refused.output
    assert vendor.requests == []


@pytest.mark.parametrize("provider", ["zoho_crm", "zoho_desk"])
def test_zoho_refresh_preserves_portal_region_and_refresh_token_across_repeated_expiry(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
    provider: str,
) -> None:
    rpc, browser, vendor = four_api_engine
    connect_zoho(rpc, browser, vendor, provider)
    url, action, args = (
        ("https://desk.zoho.eu/api/v1/myinfo", "get_current_agent", {})
        if provider == "zoho_desk"
        else (
            "https://www.zohoapis.eu/crm/v8/users?type=CurrentUser",
            "get_current_user",
            {"type": "CurrentUser"},
        )
    )
    for _ in range(2):
        vendor.responses[("GET", url)] = (401, {"error": "Expired token"})
        result, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": provider, "action": action, "arguments": args},
        )
        assert "response" in result, result
    refreshes = [
        r
        for r in vendor.requests
        if r.method == "POST" and b"grant_type=refresh_token" in r.content
    ]
    assert len(refreshes) == 2
    assert all(str(r.url) == "https://accounts.zoho.eu/oauth/v2/token" for r in refreshes)
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "connected"


def test_revoked_zoho_refresh_even_in_http_200_requires_reconnection(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = four_api_engine
    connect_zoho(rpc, browser, vendor, "zoho_crm")
    vendor.responses[("GET", "https://www.zohoapis.eu/crm/v8/users?type=CurrentUser")] = (401, {})
    vendor.responses[("POST", "https://accounts.zoho.eu/oauth/v2/token")] = (
        200,
        {"error": "invalid_grant"},
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "zoho_crm", "action": "get_current_user", "arguments": {"type": "CurrentUser"}},
    )
    assert "error" in result
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"


def test_zoho_partial_create_retains_success_ids_and_does_not_retry_the_batch(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = four_api_engine
    connect_zoho(rpc, browser, vendor, "zoho_crm")
    vendor.responses[("POST", "https://www.zohoapis.eu/crm/v8/Leads")] = (
        207,
        {
            "data": [
                {"status": "success", "code": "SUCCESS", "details": {"id": "lead-42"}},
                {"status": "error", "code": "INVALID_DATA", "message": "Missing mandatory field"},
            ]
        },
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "zoho_crm",
            "action": "create_leads",
            "arguments": {"data": [{"Last_Name": "Rao"}, {"Last_Name": "Shah"}]},
        },
    )
    assert "partial result" in result["error"]
    assert "lead-42" in result["error"] and "INVALID_DATA" in result["error"]
    sent = [r for r in vendor.requests if r.url.path.endswith("/Leads")]
    assert len(sent) == 1
    assert json.loads(sent[0].content) == {
        "data": [{"Last_Name": "Rao"}, {"Last_Name": "Shah"}],
        "trigger": [],
    }


def test_removing_zoho_revokes_its_refresh_token_at_the_verified_regional_authority(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
) -> None:
    rpc, browser, vendor = four_api_engine
    connect_zoho(rpc, browser, vendor, "zoho_crm")
    [connection] = rpc.call("connection.list")["connections"]
    rpc.call("connection.remove", {"connection_id": connection["id"]})
    assert rpc.call("connection.list")["connections"] == []
    assert vendor.requests[-1].url == "https://accounts.zoho.eu/oauth/v2/token/revoke"


def test_firecrawl_submits_one_bounded_job_and_reads_results_by_its_returned_id(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = four_api_engine
    rpc.call(
        "connection.add_key", {"connector": "firecrawl", "key": "fc-example-key", "settings": {}}
    )
    vendor.responses[("POST", "https://api.firecrawl.dev/v2/crawl")] = (
        200,
        {"success": True, "id": "job-42", "url": "https://api.firecrawl.dev/v2/crawl/job-42"},
    )
    vendor.responses[("GET", "https://api.firecrawl.dev/v2/crawl/job-42")] = (
        200,
        {
            "success": True,
            "status": "completed",
            "total": 1,
            "completed": 1,
            "data": [
                {
                    "markdown": "Acme makes widgets.",
                    "metadata": {"sourceURL": "https://acme.example"},
                }
            ],
        },
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "firecrawl",
            "action": "start_crawl",
            "arguments": {"url": "https://acme.example", "limit": 2},
        },
    )
    if "approval_id" in result:
        rpc.call("approval.decide", {"approval_id": result["approval_id"], "decision": "approve"})
        updates_until_settled(rpc)
    submitted = [r for r in vendor.requests if r.method == "POST" and r.url.path == "/v2/crawl"]
    assert len(submitted) == 1
    assert json.loads(submitted[0].content) == {"url": "https://acme.example", "limit": 2}
    assert submitted[0].headers["authorization"] == "Bearer fc-example-key"
    read, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "firecrawl", "action": "get_crawl", "arguments": {"id": "job-42"}},
    )
    assert read["response"]["status"] == "completed"
    assert read["response"]["data"][0]["markdown"] == "Acme makes widgets."


@pytest.mark.parametrize(
    "fields", [{"status": "Closed"}, {"status": "Closed", "cf": {"cf_customer_tier": "Enterprise"}}]
)
def test_zoho_desk_ticket_change_uses_the_portal_header_and_patch_body(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
    fields: Json,
) -> None:
    rpc, browser, vendor = four_api_engine
    connect_zoho(rpc, browser, vendor, "zoho_desk")
    vendor.responses[("PATCH", "https://desk.zoho.eu/api/v1/tickets/42")] = (
        200,
        {"id": "42", "status": "Closed"},
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "zoho_desk",
            "action": "update_ticket",
            "arguments": {"ticketId": "42", **fields},
        },
    )
    assert result["response"]["status"] == "Closed"
    [sent] = [r for r in vendor.requests if r.method == "PATCH"]
    assert sent.headers["orgid"] == "7001"
    assert json.loads(sent.content) == fields


@pytest.mark.parametrize(
    "blocked",
    [
        {"headers": {"Authorization": "Bearer third-party-key"}},
        {"actions": [{"type": "executeJavascript", "script": "return document.cookie"}]},
        {"webhook": {"url": "https://elsewhere.example/hook"}},
        {"alexandria": {"tools": ["arbitrary-external-tool"]}},
    ],
)
def test_firecrawl_rejects_unoffered_nested_execution_options_before_submission(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
    blocked: Json,
) -> None:
    rpc, _, vendor = four_api_engine
    rpc.call(
        "connection.add_key", {"connector": "firecrawl", "key": "fc-example-key", "settings": {}}
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "firecrawl",
            "action": "start_crawl",
            "arguments": {"url": "https://acme.example", "limit": 2, "scrapeOptions": blocked},
        },
    )
    assert "error" in result
    assert not any(r.method == "POST" for r in vendor.requests)


@pytest.mark.parametrize(
    ("action", "path"), [("get_crawl", "crawl"), ("get_batch_scrape", "batch/scrape")]
)
def test_firecrawl_reads_subsequent_result_pages_with_a_numeric_offset_on_the_same_job(
    four_api_engine: tuple[Rpc, TestClient, FourApis],
    fake_openai: FakeOpenAI,
    action: str,
    path: str,
) -> None:
    rpc, _, vendor = four_api_engine
    rpc.call(
        "connection.add_key", {"connector": "firecrawl", "key": "fc-example-key", "settings": {}}
    )
    vendor.responses[("GET", f"https://api.firecrawl.dev/v2/{path}/job-42?skip=26")] = (
        200,
        {"success": True, "status": "completed", "data": [{"markdown": "Page 27"}]},
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "firecrawl", "action": action, "arguments": {"id": "job-42", "skip": 26}},
    )
    assert result["response"]["data"][0]["markdown"] == "Page 27"
