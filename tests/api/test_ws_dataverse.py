"""Dataverse setup and sales records through the public engine socket and vendor HTTP."""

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
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

TENANT = "11111111-2222-3333-4444-555555555555"
USER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
ORG = "bbbbbbbb-cccc-dddd-eeee-ffffffffffff"
RECORD = "cccccccc-dddd-eeee-ffff-000000000000"
ENVIRONMENT = "https://acme.api.crm4.dynamics.com"
SETTINGS = {"environment": ENVIRONMENT, "tenant": TENANT}


class DataverseVendor:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.refreshed = False
        self.refuse_refresh = False
        self.subject = "Existing lead"
        self.conflict = False
        self.next_link: str | None = None
        self.deny_access = False
        self.user = USER
        self.organization = ORG
        self.identity_timeout = False

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url == f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token":
            form = dict(parse_qsl(request.content.decode()))
            assert form["client_id"] == "atlas-dataverse-client"
            assert form["client_secret"] == "dataverse-secret"
            if form["grant_type"] == "refresh_token":
                if self.refuse_refresh:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                self.refreshed = True
                self.deny_access = False
                return httpx.Response(200, json={"access_token": "dv-new", "expires_in": 3600})
            assert form["code_verifier"]
            return httpx.Response(
                200,
                json={
                    "access_token": "dv-access",
                    "refresh_token": "dv-refresh",
                    "expires_in": 3600,
                    "scope": f"{ENVIRONMENT}/user_impersonation",
                },
            )
        assert request.url.host == "acme.api.crm4.dynamics.com"
        assert request.headers["authorization"] in {"Bearer dv-access", "Bearer dv-new"}
        if self.deny_access:
            return httpx.Response(
                401, json={"error": {"code": "0x80040265", "message": "Expired token"}}
            )
        if request.url.path == "/api/data/v9.2/WhoAmI":
            if self.identity_timeout:
                raise httpx.ReadTimeout("Identity unavailable", request=request)
            return httpx.Response(
                200, json={"OrganizationId": self.organization, "UserId": self.user}
            )
        if request.url.path == f"/api/data/v9.2/systemusers({self.user})":
            return httpx.Response(
                200, json={"fullname": "Priya Rao", "internalemailaddress": "priya@acme.com"}
            )
        if request.url.path.startswith("/api/data/v9.2/EntityDefinitions"):
            return self.metadata(request)
        return self.records(request)

    def metadata(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/data/v9.2/EntityDefinitions(LogicalName='lead')":
            return httpx.Response(
                200,
                json={
                    "LogicalName": "lead",
                    "EntitySetName": "leads",
                    "PrimaryIdAttribute": "leadid",
                    "IsOptimisticConcurrencyEnabled": True,
                },
            )
        if request.url.path == "/api/data/v9.2/EntityDefinitions(LogicalName='lead')/Attributes":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "LogicalName": "leadid",
                            "AttributeType": "Uniqueidentifier",
                            "IsValidForRead": True,
                        },
                        {
                            "LogicalName": "subject",
                            "AttributeType": "String",
                            "IsValidForRead": True,
                            "IsValidForCreate": True,
                            "IsValidForUpdate": True,
                        },
                        {
                            "LogicalName": "lastname",
                            "AttributeType": "String",
                            "IsValidForRead": True,
                            "IsValidForCreate": True,
                            "IsValidForUpdate": True,
                        },
                        {
                            "LogicalName": "ownerid",
                            "AttributeType": "Owner",
                            "IsValidForRead": True,
                            "IsValidForCreate": True,
                            "IsValidForUpdate": True,
                        },
                    ]
                },
            )
        if (
            request.url.path == "/api/data/v9.2/EntityDefinitions(LogicalName='lead')/Attributes/"
            "Microsoft.Dynamics.CRM.StringAttributeMetadata"
        ):
            return httpx.Response(
                200,
                json={
                    "value": [
                        {"LogicalName": "subject", "MaxLength": 300},
                        {"LogicalName": "lastname", "MaxLength": 50},
                    ]
                },
            )
        raise AssertionError(f"Unexpected metadata request: {request.method} {request.url}")

    def records(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/data/v9.2/leads" and request.method == "GET":
            assert request.url.params["$select"] == "leadid,subject"
            assert request.url.params["$filter"] == "contains(subject,'O''Brien')"
            assert request.headers["prefer"] == "odata.maxpagesize=25"
            if "$skiptoken" in request.url.params:
                assert str(request.url) == self.next_link
                return httpx.Response(
                    200, json={"value": [{"leadid": RECORD, "subject": "Next page"}]}
                )
            body: Json = {
                "value": [{"leadid": RECORD, "subject": "O'Brien deal", "@odata.etag": 'W/"42"'}]
            }
            if self.next_link:
                body["@odata.nextLink"] = self.next_link
            return httpx.Response(200, json=body)
        if request.url.path == "/api/data/v9.2/leads" and request.method == "POST":
            self.subject = json.loads(request.content)["subject"]
            return httpx.Response(
                204, headers={"OData-EntityId": ENVIRONMENT + f"/api/data/v9.2/leads({RECORD})"}
            )
        if request.url.path.lower() == f"/api/data/v9.2/leads({RECORD})":
            if request.method == "PATCH":
                assert request.headers["if-match"] == 'W/"42"'
                if self.conflict:
                    return httpx.Response(
                        412, json={"error": {"code": "0x80060882", "message": "Version mismatch"}}
                    )
                self.subject = json.loads(request.content)["subject"]
                return httpx.Response(204)
            return httpx.Response(
                200, json={"leadid": RECORD, "subject": self.subject, "@odata.etag": 'W/"43"'}
            )
        raise AssertionError(f"Unexpected vendor request: {request.method} {request.url}")


def dataverse_providers(vendor: DataverseVendor) -> Providers:
    provider = Provider(
        OAuthApp(
            "dataverse",
            "Microsoft Dataverse",
            "atlas-dataverse-client",
            "dataverse-secret",
            "",
            "",
            (),
        ),
        httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
    )
    return Providers(provider)


@pytest.fixture
def dataverse_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient, DataverseVendor]]:
    vendor = DataverseVendor()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=dataverse_providers(vendor),
                run_briefs=False,
                restart_within=0,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def connect_dataverse(rpc: Rpc, browser: TestClient) -> Json:
    started = rpc.call("connection.start", {"provider": "dataverse", "settings": SETTINGS})
    query = dict(parse_qsl(urlsplit(str(started["url"])).query))
    page = browser.get("/oauth/callback", params={"code": "one-time-code", "state": query["state"]})
    assert "is connected" in page.text
    return rpc.call("connection.list")["connections"][0]


def test_dataverse_connects_with_its_selected_environment_and_own_entra_client(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
) -> None:
    rpc, browser, _ = dataverse_engine
    started = rpc.call("connection.start", {"provider": "dataverse", "settings": SETTINGS})
    asked = dict(parse_qsl(urlsplit(str(started["url"])).query))
    assert started["url"].startswith(
        f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/authorize?"
    )
    assert set(asked["scope"].split()) == {f"{ENVIRONMENT}/.default", "offline_access"}
    assert asked["client_id"] == "atlas-dataverse-client"
    assert asked["code_challenge_method"] == "S256"
    page = browser.get("/oauth/callback", params={"code": "code", "state": asked["state"]})
    assert "is connected" in page.text
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["address"] == "priya@acme.com"
    assert connection["settings"] == SETTINGS


def test_dataverse_discovers_and_queries_verified_sales_columns(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, _ = dataverse_engine
    connect_dataverse(rpc, browser)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "dataverse",
            "action": "query_records",
            "arguments": {
                "table": "lead",
                "select": ["leadid", "subject"],
                "filters": [{"field": "subject", "operator": "contains", "value": "O'Brien"}],
            },
        },
    )
    assert result["response"]["value"][0]["leadid"] == RECORD
    found, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "dataverse", "query": "sales records"}
    )
    assert found["usage_guides"]["dataverse"] == "using-dataverse"


@pytest.mark.parametrize(
    ("action", "record_id"),
    [("create_record", None), ("update_record", RECORD), ("update_record", RECORD.upper())],
)
def test_dataverse_writes_are_read_back_and_updates_keep_the_exact_etag(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
    action: str,
    record_id: str | None,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    arguments: Json = {"table": "lead", "fields": {"subject": "Requested lead"}}
    if action == "update_record":
        arguments.update({"id": record_id, "etag": 'W/"42"'})
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "dataverse", "action": action, "arguments": arguments},
    )
    assert result["response"]["verification"]["matches"] is True
    assert result["response"]["record"]["subject"] == "Requested lead"
    assert (
        len(
            [
                r
                for r in vendor.requests
                if r.method in {"POST", "PATCH"} and r.url.host != "login.microsoftonline.com"
            ]
        )
        == 1
    )


@pytest.mark.parametrize(
    "environment",
    [
        "https://acme.api.crm4.dynamics.com.attacker.example",
        "http://acme.crm.dynamics.com",
        "https://acme.crm9.dynamics.com",
        "https://acme.crm.dynamics.cn",
        "https://user:password@acme.crm.dynamics.com",
        "https://acme.crm.dynamics.com:443",
        "https://acme.crm.dynamics.com/api/data/v9.2/WhoAmI",
        "https://127.0.0.1",
    ],
)
def test_dataverse_refuses_untrusted_or_unsupported_environment_before_signin(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    environment: str,
) -> None:
    rpc, _, vendor = dataverse_engine
    with pytest.raises(RpcError):
        rpc.call(
            "connection.start",
            {"provider": "dataverse", "settings": {**SETTINGS, "environment": environment}},
        )
    assert vendor.requests == []


@pytest.mark.parametrize(
    "fields",
    [
        {"ownerid": USER},
        {"statecode": 1},
        {"subject": "x" * 301},
        {"subject": 7},
        {"subject@odata.bind": "/systemusers(" + USER + ")"},
    ],
)
def test_dataverse_refuses_ownership_status_wrong_types_and_invalid_lengths_before_write(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
    fields: Json,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "dataverse",
            "action": "update_record",
            "arguments": {"table": "lead", "id": RECORD, "etag": 'W/"42"', "fields": fields},
        },
    )
    assert "error" in result
    assert not [r for r in vendor.requests if r.method == "PATCH"]


def test_dataverse_reports_concurrency_conflict_without_repeating_the_write(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    vendor.conflict = True
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "dataverse",
            "action": "update_record",
            "arguments": {
                "table": "lead",
                "id": RECORD,
                "etag": 'W/"42"',
                "fields": {"subject": "New"},
            },
        },
    )
    assert "Read it again" in result["error"]
    assert len([r for r in vendor.requests if r.method == "PATCH"]) == 1


def test_dataverse_refresh_keeps_selected_tenant_environment_and_account(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connection = connect_dataverse(rpc, browser)
    vendor.deny_access = True
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "dataverse", "action": "get_identity"}
    )
    assert result["response"]["UserId"] == USER
    assert vendor.refreshed is True
    [current] = rpc.call("connection.list")["connections"]
    assert current["id"] == connection["id"]
    assert current["settings"] == SETTINGS


def test_dataverse_revoked_refresh_requires_reconnect(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    vendor.deny_access = vendor.refuse_refresh = True
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "dataverse", "action": "get_identity"}
    )
    assert "reconnect" in result["error"].lower()
    assert rpc.call("connection.list")["connections"][0]["state"] == "needs_reconnect"


def test_dataverse_paging_keeps_the_provider_url_and_original_query(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    vendor.next_link = (
        ENVIRONMENT + "/api/data/v9.2/leads?$select=leadid%2Csubject"
        "&$filter=contains%28subject%2C%27O%27%27Brien%27%29&$skiptoken=cookie%253Cnext%253E"
    )
    arguments: Json = {
        "table": "lead",
        "select": ["leadid", "subject"],
        "filters": [{"field": "subject", "operator": "contains", "value": "O'Brien"}],
    }
    first, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "dataverse", "action": "query_records", "arguments": arguments},
    )
    assert first["response"]["has_more"] is True
    second, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "dataverse",
            "action": "query_records",
            "arguments": {**arguments, "cursor": first["response"]["cursor"]},
        },
    )
    assert second["response"]["value"][0]["subject"] == "Next page"
    assert second["response"]["has_more"] is False


def test_dataverse_accounts_with_the_same_email_keep_distinct_verified_users(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
) -> None:
    rpc, browser, vendor = dataverse_engine
    first = connect_dataverse(rpc, browser)
    vendor.user = "dddddddd-eeee-ffff-0000-111111111111"
    connect_dataverse(rpc, browser)
    accounts = rpc.call("connection.list")["connections"]
    assert len(accounts) == 2
    assert len({account["id"] for account in accounts}) == 2
    assert {account["address"] for account in accounts} == {"priya@acme.com"}
    rpc.call("connection.remove", {"connection_id": first["id"]})
    assert len(rpc.call("connection.list")["connections"]) == 1


def test_dataverse_does_not_store_an_unverified_organization_identity(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
) -> None:
    rpc, browser, vendor = dataverse_engine
    vendor.organization = "not-an-organization-id"
    started = rpc.call("connection.start", {"provider": "dataverse", "settings": SETTINGS})
    state = dict(parse_qsl(urlsplit(str(started["url"])).query))["state"]
    page = browser.get("/oauth/callback", params={"code": "code", "state": state})
    assert "is connected" not in page.text
    assert rpc.call("connection.list")["connections"] == []


@pytest.mark.parametrize(
    "changed",
    [{"select": ["subject"]}, {"page_size": 100}, {"cursor": "https://attacker.example/next"}],
)
def test_dataverse_cursor_cannot_replace_the_original_query(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
    changed: Json,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    vendor.next_link = (
        ENVIRONMENT + "/api/data/v9.2/leads?$select=leadid,subject"
        "&$filter=contains(subject,'O''Brien')&$skiptoken=next"
    )
    arguments: Json = {
        "table": "lead",
        "select": ["leadid", "subject"],
        "filters": [{"field": "subject", "operator": "contains", "value": "O'Brien"}],
    }
    first, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "dataverse", "action": "query_records", "arguments": arguments},
    )
    before = len(
        [request for request in vendor.requests if request.url.path == "/api/data/v9.2/leads"]
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "dataverse",
            "action": "query_records",
            "arguments": {**arguments, "cursor": first["response"]["cursor"], **changed},
        },
    )
    assert "cursor" in result["error"].lower()
    assert (
        len([request for request in vendor.requests if request.url.path == "/api/data/v9.2/leads"])
        == before
    )


@pytest.mark.parametrize(
    "next_link",
    [
        "https://attacker.example/next?$skiptoken=next",
        ENVIRONMENT + "/api/data/v9.2/systemusers?$skiptoken=next",
    ],
)
def test_dataverse_foreign_provider_continuations_are_refused(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
    next_link: str,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    vendor.next_link = next_link
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "dataverse",
            "action": "query_records",
            "arguments": {
                "table": "lead",
                "select": ["leadid", "subject"],
                "filters": [{"field": "subject", "operator": "contains", "value": "O'Brien"}],
            },
        },
    )
    assert "outside" in result["error"]
    assert not [request for request in vendor.requests if str(request.url) == next_link]


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
def test_dataverse_guide_and_reads_obey_selected_accounts_across_general_surfaces(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    toolset: str,
) -> None:
    rpc, browser, vendor = dataverse_engine
    connection = connect_dataverse(rpc, browser)
    tools, catalogue = assemble_tools(toolset)
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        for selected in (frozenset({str(connection["id"])}), frozenset[str]()):
            context = ToolContext(
                "dataverse-surfaces",
                MemoryStore(),
                database,
                services=ServiceContext(providers=dataverse_providers(vendor)),
                run_state=RunContext(trigger="compose" if toolset == "compose" else "chat"),
                catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
                action=ActionContext(provider_connection_ids=selected),
            )
            guide = asyncio.run(
                dispatch("Skill", '{"name":"using-dataverse"}', context, offered=offered)
            )
            assert guide.ok
            before = len(vendor.requests)
            read = asyncio.run(
                dispatch(
                    "RunAppAction",
                    '{"app":"dataverse","action":"get_identity"}',
                    context,
                    offered=offered,
                )
            )
            if selected:
                assert read.ok and json.loads(read.output)["response"]["UserId"] == USER
            else:
                assert not read.ok
                assert len(vendor.requests) == before


def test_dataverse_guide_does_not_enable_a_disabled_execution_tool(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
) -> None:
    rpc, browser, vendor = dataverse_engine
    connect_dataverse(rpc, browser)
    tools, catalogue = assemble_tools("child", {"Skill"})
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        context = ToolContext(
            "disabled-dataverse",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
        )
        guide = asyncio.run(
            dispatch("Skill", '{"name":"using-dataverse"}', context, offered=offered)
        )
        assert guide.ok
        before = len(vendor.requests)
        refused = asyncio.run(
            dispatch(
                "RunAppAction",
                '{"app":"dataverse","action":"get_identity"}',
                context,
                offered=offered,
            )
        )
        assert not refused.ok
        assert len(vendor.requests) == before


def test_dataverse_callback_handles_an_unavailable_identity_without_connecting(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
) -> None:
    rpc, browser, vendor = dataverse_engine
    vendor.identity_timeout = True
    started = rpc.call("connection.start", {"provider": "dataverse", "settings": SETTINGS})
    state = dict(parse_qsl(urlsplit(str(started["url"])).query))["state"]
    page = browser.get("/oauth/callback", params={"code": "code", "state": state})
    assert page.status_code == 400 and "is connected" not in page.text
    assert rpc.call("connection.list")["connections"] == []


def test_dataverse_callback_does_not_replace_verified_tenant_with_an_unrelated_company_query(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = dataverse_engine
    started = rpc.call("connection.start", {"provider": "dataverse", "settings": SETTINGS})
    state = dict(parse_qsl(urlsplit(str(started["url"])).query))["state"]
    page = browser.get(
        "/oauth/callback", params={"code": "code", "state": state, "realmId": "unrelated-company"}
    )
    assert "is connected" in page.text
    vendor.deny_access = True
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "dataverse", "action": "get_identity"}
    )
    assert result["response"]["UserId"] == USER
