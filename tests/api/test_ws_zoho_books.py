"""Zoho Books setup and Finance cards through the engine socket and external HTTP examples."""

import asyncio
import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.zoho_books import books_app
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from atlas.tools.tool_context import ActionContext, CatalogContext, RunContext, ServiceContext
from tests.api.finance_chat import run_tool, switch_finance
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


class BooksVendor:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.records: dict[str, Json] = {
            "/contacts/58": {
                "contact_id": "58",
                "contact_name": "Acme Buyer",
                "contact_type": "customer",
                "status": "active",
                "currency_code": "USD",
                "currency_id": "97",
            },
            "/invoices/131": {
                "invoice_id": "131",
                "invoice_number": "INV-131",
                "customer_id": "58",
                "customer_name": "Acme Buyer",
                "status": "draft",
                "currency_code": "USD",
                "currency_id": "97",
                "line_items": [],
                "total": 125,
                "last_modified_time": "2026-10-26T10:00:00Z",
            },
            "/estimates/132": {
                "estimate_id": "132",
                "estimate_number": "EST-132",
                "customer_id": "58",
                "customer_name": "Acme Buyer",
                "status": "draft",
                "currency_code": "USD",
                "currency_id": "97",
                "line_items": [],
                "total": 125,
                "last_modified_time": "2026-10-26T10:00:00Z",
            },
        }
        self.readback_status: int | None = None
        self.writes: list[httpx.Request] = []
        self.returned_organization = "7001"
        self.token_domain = "https://www.zohoapis.eu"
        self.refuse_once = ""
        self.current_token = "books-access"
        self.ignore_fields = False

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/oauth/v2/token":
            form = dict(parse_qsl(request.content.decode()))
            if form["grant_type"] == "refresh_token":
                assert form["refresh_token"] == "books-refresh"
                self.current_token = "books-refreshed"
                return httpx.Response(
                    200, json={"access_token": self.current_token, "expires_in": 3600}
                )
            return httpx.Response(
                200,
                json={
                    "access_token": "books-access",
                    "refresh_token": "books-refresh",
                    "expires_in": 3600,
                    "api_domain": self.token_domain,
                },
            )
        if request.url.path == "/oauth/v2/token/revoke":
            assert dict(parse_qsl(request.content.decode())) == {"token": "books-refresh"}
            return httpx.Response(200, json={"status": "success"})
        assert request.url.host == "www.zohoapis.eu"
        assert request.headers["authorization"] == f"Zoho-oauthtoken {self.current_token}"
        assert request.url.params["organization_id"] == "7001"
        if request.url.path == self.refuse_once:
            self.refuse_once = ""
            return httpx.Response(401, json={"code": 57, "message": "expired"})
        if request.url.path == "/books/v3/organizations/7001":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "organization": {
                        "organization_id": self.returned_organization,
                        "name": "Acme",
                        "currency_code": "USD",
                    },
                },
            )
        if request.url.path == "/books/v3/users/me":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "user": {
                        "user_id": "501",
                        "name": "Priya Rao",
                        "status": "active",
                        "email_ids": [{"email": "priya@acme.com", "is_selected": True}],
                    },
                },
            )
        path = request.url.path.removeprefix("/books/v3")
        if request.method in {"POST", "PUT"}:
            self.writes.append(request)
            family = {"/contacts": "contact", "/invoices": "invoice", "/estimates": "estimate"}[
                "/" + path.split("/")[1]
            ]
            identifier = path.split("/")[-1] if request.method == "PUT" else "9001"
            root = "/" + path.split("/")[1]
            saved: Json = {
                f"{family}_id": identifier,
                "currency_code": "USD",
                "currency_id": "97",
                **(
                    {"contact_name": "Northwind", "contact_type": "customer", "status": "active"}
                    if family == "contact"
                    else {
                        "customer_id": "58",
                        "status": "draft",
                        "total": 125,
                        f"{family}_number": "DRAFT-9001",
                        "is_emailed": False,
                    }
                ),
            }
            if not self.ignore_fields:
                saved.update(json.loads(request.content))
                saved.pop("send", None)
            self.records[f"{root}/{identifier}"] = saved
            return httpx.Response(201, json={"code": 0, family: saved})
        if path in self.records:
            if self.writes and self.readback_status:
                return httpx.Response(
                    self.readback_status, json={"code": 45, "message": "unavailable"}
                )
            family = {"contacts": "contact", "invoices": "invoice", "estimates": "estimate"}[
                path.split("/")[1]
            ]
            return httpx.Response(200, json={"code": 0, family: self.records[path]})
        if path == "/contacts":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "contacts": [self.records["/contacts/58"]],
                    "page_context": {"page": 2, "per_page": 25, "has_more_page": False},
                },
            )
        if path in {"/items", "/settings/currencies", "/settings/taxes"}:
            key = {
                "/items": "items",
                "/settings/currencies": "currencies",
                "/settings/taxes": "taxes",
            }[path]
            return httpx.Response(200, json={"code": 0, key: []})
        if path == "/currencies":
            return httpx.Response(404, json={"code": 5, "message": "Invalid URL"})
        raise AssertionError(f"Unexpected Books request: {request.method} {request.url}")


@pytest.fixture
def books_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient, BooksVendor]]:
    switch_finance(zoho_books=True)
    vendor = BooksVendor()
    app = books_app("books-client", "books-secret")
    providers = Providers(
        Provider(app, httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)))
    )
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=providers, run_briefs=False, restart_within=0
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def connect_books(rpc: Rpc, browser: TestClient) -> Json:
    started = rpc.call(
        "connection.start",
        {
            "provider": "zoho_books",
            "settings": {
                "region": "eu",
                "organization": "7001",
            },
        },
    )
    asked = dict(parse_qsl(urlsplit(cast(str, started["url"])).query))
    page = browser.get("/oauth/callback", params={"code": "books-code", "state": asked["state"]})
    assert "priya@acme.com in Zoho Books (Acme) is connected" in page.text
    return asked


def test_books_connects_actual_regional_user_and_organization_and_discovers_finance_guide(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    asked = connect_books(rpc, browser)
    assert asked["scope"].split(",") == [
        "ZohoBooks.settings.READ",
        "ZohoBooks.contacts.READ",
        "ZohoBooks.contacts.CREATE",
        "ZohoBooks.contacts.UPDATE",
        "ZohoBooks.invoices.READ",
        "ZohoBooks.invoices.CREATE",
        "ZohoBooks.invoices.UPDATE",
        "ZohoBooks.estimates.READ",
        "ZohoBooks.estimates.CREATE",
        "ZohoBooks.estimates.UPDATE",
    ]
    assert (asked["access_type"], asked["prompt"]) == ("offline", "consent")
    assert vendor.requests[0].url.host == "accounts.zoho.eu"
    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {"app": "zoho_books"})
    assert result["usage_guides"]["zoho_books"] == "using-zoho-books"
    assert {"invoice_create", "estimate_update_draft", "customer_get"} <= {
        action["action"] for action in result["actions"]
    }


LINES: list[Json] = [
    {
        "item_id": "5",
        "quantity": 1,
        "description": "Onboarding",
        "unit_price": {"amount_minor": 12500, "currency": "USD"},
    }
]


def propose(fake: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    fake.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "zoho_books", "action": action, "arguments": arguments},
            call_id="books-change",
        )
    )
    fake.reply("The draft is waiting on its Finance card.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Prepare the requested Books draft and wait for my click.")
    return card_of([event for event in events if event.get("session_id") == session])


def approve(rpc: Rpc, card: Json) -> Json:
    decide(rpc, card, "approve")
    while True:
        settled = updates_until_settled(rpc)[-1]
        if settled["id"] == card["id"]:
            return settled


@pytest.mark.parametrize("family", ["invoice", "estimate"])
def test_a_document_draft_waits_on_finance_then_sends_only_bound_unsent_payload_once(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
    family: str,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    card = propose(fake_openai, rpc, f"{family}_create", {"customer_id": "58", "lines": LINES})
    assert not vendor.writes
    assert card["kind"] == "finance.write"
    assert card["body"]["finance"]["money"] == {
        "amount_minor": 12500,
        "currency": "USD",
        "display": "$125.00",
    }
    settled = approve(rpc, card)
    assert settled["status"] == "sent"
    [written] = vendor.writes
    assert written.url.path == f"/books/v3/{family}s"
    assert dict(written.url.params) == {"organization_id": "7001", "send": "false"}
    assert json.loads(written.content) == {
        "customer_id": "58",
        "line_items": [{"item_id": "5", "quantity": 1, "rate": 125.0, "description": "Onboarding"}],
        "send": False,
    }
    assert "It was not sent" in settled["body"]["finance"]["outcome"]


@pytest.mark.parametrize("status", [401, 429, 503, 200])
def test_accepted_create_with_failed_verification_is_unknown_and_never_submitted_again(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
    status: int,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    card = propose(fake_openai, rpc, "invoice_create", {"customer_id": "58", "lines": LINES})
    vendor.readback_status = status
    settled = approve(rpc, card)
    assert settled["status"] == "unknown"
    assert len(vendor.writes) == 1
    assert "check it" in settled["lifecycle"]["problem"].lower()
    assert "9001" in settled["lifecycle"]["problem"]


def test_provider_ignoring_draft_fields_is_not_reported_as_a_verified_change(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    vendor.ignore_fields = True
    card = propose(fake_openai, rpc, "invoice_create", {"customer_id": "58", "lines": LINES})
    settled = approve(rpc, card)
    assert settled["status"] == "unknown"
    assert len(vendor.writes) == 1


@pytest.mark.parametrize("family,identifier", [("invoice", "131"), ("estimate", "132")])
def test_an_existing_sent_document_is_refused_before_a_card_or_write(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
    family: str,
    identifier: str,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    vendor.records[f"/{family}s/{identifier}"]["status"] = "sent"
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {
            "app": "zoho_books",
            "action": f"{family}_update_draft",
            "arguments": {f"{family}_id": identifier, "lines": LINES},
        },
    )
    assert "draft" in result["error"].lower()
    assert not vendor.writes


def test_a_draft_changed_after_review_stops_without_writing(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    card = propose(fake_openai, rpc, "invoice_update_draft", {"invoice_id": "131", "lines": LINES})
    vendor.records["/invoices/131"]["total"] = 500
    settled = approve(rpc, card)
    assert settled["status"] == "failed"
    assert "changed" in settled["lifecycle"]["problem"].lower()
    assert not vendor.writes


@pytest.mark.parametrize(
    "bad",
    [
        {"lines": []},
        {"lines": [{**LINES[0], "quantity": -1}]},
        {"send": True},
        {"organization_id": "9999"},
        {"lines": [{**LINES[0], "unit_price": {"amount_minor": 12500, "currency": "EUR"}}]},
    ],
)
def test_unsupported_or_wrong_currency_inputs_are_refused_without_writing(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
    bad: Json,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {
            "app": "zoho_books",
            "action": "invoice_create",
            "arguments": {"customer_id": "58", "lines": LINES, **bad},
        },
    )
    assert result["error"]
    assert not vendor.writes


def test_books_pagination_keeps_customer_filter_and_financial_read_normalizes_money(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    listed, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {
            "app": "zoho_books",
            "action": "customers_list",
            "arguments": {"page": 2, "per_page": 25},
        },
    )
    assert listed["accounts"][0]["response"]["page_context"]["has_more_page"] is False
    assert dict(vendor.requests[-1].url.params) == {
        "organization_id": "7001",
        "contact_type": "customer",
        "page": "2",
        "per_page": "25",
    }
    read, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {
            "app": "zoho_books",
            "action": "invoice_get",
            "arguments": {"invoice_id": "131"},
        },
    )
    assert read["accounts"][0]["response"]["total"] == {
        "amount_minor": 12500,
        "currency": "USD",
        "display": "$125.00",
    }


@pytest.mark.parametrize(
    "action,endpoint",
    [
        ("items_list", "/books/v3/items"),
        ("currencies_list", "/books/v3/settings/currencies"),
        ("taxes_list", "/books/v3/settings/taxes"),
    ],
)
def test_draft_setup_reads_use_the_documented_item_currency_and_tax_resources(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
    action: str,
    endpoint: str,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "zoho_books", "action": action}
    )
    assert "accounts" in result, result
    assert vendor.requests[-1].url.path == endpoint


@pytest.mark.parametrize("wrong", ["organization", "region"])
def test_mismatched_organization_or_region_does_not_connect(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    wrong: str,
) -> None:
    rpc, browser, vendor = books_engine
    if wrong == "organization":
        vendor.returned_organization = "9999"
    else:
        vendor.token_domain = "https://www.zohoapis.com"
    started = rpc.call(
        "connection.start",
        {
            "provider": "zoho_books",
            "settings": {
                "region": "eu",
                "organization": "7001",
            },
        },
    )
    asked = dict(parse_qsl(urlsplit(cast(str, started["url"])).query))
    browser.get("/oauth/callback", params={"code": "books-code", "state": asked["state"]})
    assert rpc.call("connection.list")["connections"] == []


def test_switched_off_finance_is_enforced_when_a_pending_card_is_approved(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    card = propose(fake_openai, rpc, "invoice_create", {"customer_id": "58", "lines": LINES})
    switch_finance(zoho_books=False)
    settled = approve(rpc, card)
    assert settled["status"] == "failed"
    assert not vendor.writes


def test_customer_creation_uses_contact_persons_and_update_preserves_unrelated_people(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    card = propose(
        fake_openai,
        rpc,
        "customer_create",
        {
            "name": "Northwind",
            "company_name": "Northwind Ltd",
            "email": "ap@northwind.com",
        },
    )
    assert approve(rpc, card)["status"] == "sent"
    assert json.loads(vendor.writes[0].content) == {
        "contact_name": "Northwind",
        "company_name": "Northwind Ltd",
        "contact_type": "customer",
        "contact_persons": [{"email": "ap@northwind.com", "is_primary_contact": True}],
    }
    card = propose(
        fake_openai,
        rpc,
        "customer_update",
        {
            "customer_id": "58",
            "name": "Acme Buyer Renamed",
            "company_name": "Acme Ltd",
        },
    )
    assert approve(rpc, card)["status"] == "sent"
    assert json.loads(vendor.writes[1].content) == {
        "contact_name": "Acme Buyer Renamed",
        "company_name": "Acme Ltd",
        "contact_type": "customer",
    }


@pytest.mark.parametrize("family,identifier", [("invoice", "131"), ("estimate", "132")])
def test_an_unchanged_draft_can_be_updated_and_remains_unsent(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
    family: str,
    identifier: str,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    card = propose(
        fake_openai, rpc, f"{family}_update_draft", {f"{family}_id": identifier, "lines": LINES}
    )
    settled = approve(rpc, card)
    assert settled["status"] == "sent"
    [written] = vendor.writes
    assert written.method == "PUT"
    assert written.url.path == f"/books/v3/{family}s/{identifier}"
    assert json.loads(written.content)["send"] is False


def test_expired_access_refreshes_in_same_region_retains_organization_and_disconnect_revokes(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    vendor.refuse_once = "/books/v3/invoices/131"
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {
            "app": "zoho_books",
            "action": "invoice_get",
            "arguments": {"invoice_id": "131"},
        },
    )
    assert result["accounts"][0]["response"]["invoice_id"] == "131"
    assert any(
        request.url.host == "accounts.zoho.eu" and b"grant_type=refresh_token" in request.content
        for request in vendor.requests
    )
    [connection] = rpc.call("connection.list")["connections"]
    rpc.call("connection.remove", {"connection_id": connection["id"]})
    assert rpc.call("connection.list")["connections"] == []
    assert vendor.requests[-1].url.host == "accounts.zoho.eu"
    assert vendor.requests[-1].url.path == "/oauth/v2/token/revoke"


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
def test_finance_reads_and_guides_follow_account_restrictions_on_all_general_surfaces(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    toolset: str,
) -> None:
    rpc, browser, vendor = books_engine
    connect_books(rpc, browser)
    [connected] = rpc.call("connection.list")["connections"]
    tools, catalog = assemble_tools(toolset)
    offered = capability_names(tools, catalog)
    providers = Providers(
        Provider(
            books_app("books-client", "books-secret"),
            httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
        )
    )
    selections: tuple[tuple[frozenset[str], bool], ...] = (
        (frozenset({connected["id"]}), True),
        (frozenset(), False),
    )
    with closing(connect()) as database:
        for selected, expected in selections:
            context = ToolContext(
                "books-surface",
                MemoryStore(),
                database,
                services=ServiceContext(providers=providers),
                run_state=RunContext(trigger="compose" if toolset == "compose" else "chat"),
                catalog=CatalogContext(offered=offered, tool_catalog=catalog),
                action=ActionContext(provider_connection_ids=selected),
            )
            loaded = asyncio.run(
                dispatch("Skill", '{"name":"using-zoho-books"}', context, offered=offered)
            )
            assert loaded.ok
            read = asyncio.run(
                dispatch(
                    "RunFinanceRead",
                    json.dumps(
                        {
                            "app": "zoho_books",
                            "action": "invoice_get",
                            "arguments": {"invoice_id": "131"},
                        }
                    ),
                    context,
                    offered=offered,
                )
            )
            assert read.ok is expected, read.output
