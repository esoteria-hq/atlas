"""Prospeo, RocketReach, Anymail Finder and Findymail on Find people, TheirStack and Store Leads on
Research, each signing in through its MCP server as its live metadata lays it out (Prospeo's
sign-in server naming another issuer, Anymail Finder's giving no refresh token): a lookup that
spends credits proposes a cost card with its estimate from the app's sheet (Prospeo's mobile costs
more; TheirStack's search is held to 25 results; its webhook's cost is said in words) and the
balance from its free read; RocketReach's account (it holds the raw API key) and TheirStack's
subscription, invoice, team, list-delete and dataset tools are never offered."""

import json
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app, query, start
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.mcp_prospecting_vendors import (
    serve_prospeo_tools,
    serve_rocketreach_tools,
    serve_theirstack_tools,
)

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")


def connected(
    rpc: Rpc, browser: TestClient, fakes: dict[str, FakeMcpVendor], app: str
) -> FakeMcpVendor:
    """Priya's connection to `app`; its requests start empty after."""
    fake = fakes[app]
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[Json, Json]:
    """A chat run in which the model calls RunAppAction once: the card it proposed and what the
    tool gave back to the model."""
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Find Priya Shah's mobile at acme.com")
    output = result_item(fake_openai, "call-1")["output"]
    return card_of(events), json.loads(output)


@pytest.mark.parametrize(
    ("app", "page", "scopes", "resource"),
    [
        # Prospeo's sign-in server, at its MCP host, names prod.prospeo.io as its issuer.
        (
            "prospeo",
            "https://prod.prospeo.io/api/v2/oauth/authorize",
            "mcp",
            "https://mcp.prospeo.io",
        ),
        # RocketReach's resource is its MCP host, as Hunter's is.
        (
            "rocketreach",
            "https://rocketreach.co/mcp-oauth/authorize",
            "rocketreach:read",
            "https://mcp.rocketreach.co",
        ),
        (
            "anymailfinder",
            "https://api.anymailfinder.com/oauth/authorize",
            "mcp",
            "https://api.anymailfinder.com/mcp",
        ),
        (
            "findymail",
            "https://app.findymail.com/oauth/authorize",
            "mcp:full",
            "https://mcp.findymail.com/mcp",
        ),
        (
            "theirstack",
            "https://api.theirstack.com/mcp/authorize",
            "openid email profile",
            "https://api.theirstack.com/mcp",
        ),
        (
            "storeleads",
            "https://storeleads.app/oauth2/authorize",
            "domains.read",
            "https://storeleads.app/mcp",
        ),
    ],
)
def test_each_signs_in_on_its_own_page_asking_its_scopes(
    rpc: Rpc,
    browser: TestClient,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    app: str,
    page: str,
    scopes: str,
    resource: str,
) -> None:
    fake = fake_prospecting_apps[app]

    url = start(rpc, app)
    code = fake.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == page
    assert (query(url)["scope"], query(url)["resource"]) == (scopes, resource)
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["state"]) == (app, "connected")
    # None publishes what its account read answers, so each is the rep's one account there.
    assert connection["address"] == ""


def test_each_is_on_its_shelf_and_store_leads_says_it_needs_the_pro_plan(rpc: Rpc) -> None:
    listed = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}

    shelves = {app: listed[app]["shelf"] for app in ("prospeo", "theirstack", "storeleads")}
    assert shelves == {"prospeo": "find_people", "theirstack": "research", "storeleads": "research"}
    assert all(listed[app]["shelf"] == "find_people" for app in ("rocketreach", "anymailfinder"))
    assert listed["findymail"]["shelf"] == "find_people"
    assert listed["storeleads"]["reads"].endswith("(needs a Store Leads Pro plan or above)")


@pytest.fixture
def prospeo(
    rpc: Rpc, browser: TestClient, fake_prospecting_apps: dict[str, FakeMcpVendor]
) -> FakeMcpVendor:
    """Priya's Prospeo, connected, its server listing some of Prospeo's tools."""
    serve_prospeo_tools(fake_prospecting_apps["prospeo"])
    return connected(rpc, browser, fake_prospecting_apps, "prospeo")


def test_a_mobile_lookup_in_prospeo_proposes_a_cost_card_with_its_estimate_and_spends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, prospeo: FakeMcpVendor
) -> None:
    arguments = {"full_name": "Priya Shah", "company_website": "acme.com", "enrich_mobile": True}

    card, output = propose(
        fake_openai, rpc, {"app": "prospeo", "action": "enrich_person", "arguments": arguments}
    )

    assert card["kind"] == "credits.spend"
    assert card["summary"] == "Run enrich_person in Prospeo"
    # A mobile costs 10 credits rather than an email's 1, only when Prospeo finds it.
    shown = card["app_action"]
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (10.0, True, 99.0)
    assert shown["warnings"] == []
    assert output["message"].startswith(
        "Proposed: running enrich_person in Prospeo (up to 10 credits, only when Prospeo finds"
        " something; the user has 99)"
    )
    assert [tool for tool, _ in prospeo.tool_calls] == ["get_account_info"]


def test_prospeos_search_says_what_its_lookups_cost_and_runs_its_suggestions_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, prospeo: FakeMcpVendor
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"query": "enrich person suggestions", "app": "prospeo"},
    )

    found = {action["action"]: action for action in result["actions"]}
    assert found["search_suggestions"]["runs"] == "at once"
    assert found["enrich_person"]["costs"] == (
        "1 credit (10 with enrich_mobile or only_verified_mobile), only when Prospeo finds"
        " something"
    )


@pytest.fixture
def theirstack(
    rpc: Rpc, browser: TestClient, fake_prospecting_apps: dict[str, FakeMcpVendor]
) -> FakeMcpVendor:
    """Priya's TheirStack, connected, its server listing some of TheirStack's tools."""
    serve_theirstack_tools(fake_prospecting_apps["theirstack"])
    return connected(rpc, browser, fake_prospecting_apps, "theirstack")


def test_theirstacks_search_says_a_company_search_costs_3_a_company_and_asks_at_most_25(
    fake_openai: FakeOpenAI, rpc: Rpc, theirstack: FakeMcpVendor
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"query": "search companies using snowflake", "app": "theirstack"},
    )

    found = result["actions"][0]
    assert (found["action"], found["at_most"]) == ("search_companies", {"limit": 25})
    assert found["costs"] == "3 credits for each one of limit, only when TheirStack finds something"


def test_a_theirstack_company_search_is_held_to_25_results_and_its_card_estimates_them(
    fake_openai: FakeOpenAI, rpc: Rpc, theirstack: FakeMcpVendor
) -> None:
    search = {"company_technology_slug_or": ["snowflake"], "limit": 500}

    card, _ = propose(
        fake_openai, rpc, {"app": "theirstack", "action": "search_companies", "arguments": search}
    )

    shown = card["app_action"]
    assert {argument["name"]: argument["value"] for argument in shown["runs_on"]}["Limit"] == "25"
    # 3 credits a company returned.
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (75.0, True, 2380.0)


def test_a_theirstack_search_left_without_a_limit_is_estimated_at_25(
    fake_openai: FakeOpenAI, rpc: Rpc, theirstack: FakeMcpVendor
) -> None:
    search = {"company_technology_slug_or": ["snowflake"]}

    card, _ = propose(
        fake_openai, rpc, {"app": "theirstack", "action": "search_companies", "arguments": search}
    )

    assert card["app_action"]["estimated_credits"] == 75.0


def test_creating_a_theirstack_webhook_says_what_its_events_cost_on_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, theirstack: FakeMcpVendor
) -> None:
    hook = {"search_id": "12", "url": "https://hooks.acme.com/theirstack"}

    card, _ = propose(
        fake_openai, rpc, {"app": "theirstack", "action": "create_webhook", "arguments": hook}
    )

    shown = card["app_action"]
    assert shown["estimated_credits"] is None
    [costs] = shown["warnings"]
    assert costs.startswith("TheirStack's create_webhook costs no one figure: each job it sends")
    assert [tool for tool, _ in theirstack.tool_calls] == ["get_billing_credit_balance"]


# TheirStack's documented subscription, invoice, team, list-delete and dataset tools
# (theirstack.com/en/docs/mcp/tools, 2026-10-12), and RocketReach's account, whose answer holds
# the raw API key (docs.rocketreach.co/reference/mcp-tools).
NEVER_RUN = [
    ("theirstack", "TheirStack", "cancel_subscription"),
    ("theirstack", "TheirStack", "cancel_billing_invoice"),
    ("theirstack", "TheirStack", "add_member_to_team"),
    ("theirstack", "TheirStack", "delete_company_list"),
]


@pytest.mark.parametrize(("app", "name", "action"), NEVER_RUN)
def test_each_never_offered_tool_is_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    app: str,
    name: str,
    action: str,
) -> None:
    result, _ = run_tool(fake_openai, rpc, "RunAppAction", {"app": app, "action": action})

    assert result["error"].endswith(
        f"{name}'s {action}. Tell the user they can do it in {name} themselves."
    )
    assert all(fake.requests == [] for fake in fake_prospecting_apps.values())


def test_theirstacks_never_tools_never_show_in_search(
    fake_openai: FakeOpenAI, rpc: Rpc, theirstack: FakeMcpVendor
) -> None:
    words = "cancel subscription invoice add member team delete remove list datasets"

    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": words, "app": "theirstack"}
    )

    assert {action["action"] for action in result["actions"]} == {
        "get_company_lists",
        "remove_companies_from_list",
        "get_datasets",
    }


@pytest.fixture
def rocketreach(
    rpc: Rpc, browser: TestClient, fake_prospecting_apps: dict[str, FakeMcpVendor]
) -> FakeMcpVendor:
    """Priya's RocketReach, connected, its server listing some of RocketReach's tools."""
    serve_rocketreach_tools(fake_prospecting_apps["rocketreach"])
    return connected(rpc, browser, fake_prospecting_apps, "rocketreach")


def test_rocketreachs_search_runs_at_once_and_a_lookup_waits_on_a_card_without_its_account(
    fake_openai: FakeOpenAI, rpc: Rpc, rocketreach: FakeMcpVendor
) -> None:
    searched, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "rocketreach", "action": "person_search", "arguments": {"query": "Ada"}},
    )
    card, _ = propose(
        fake_openai,
        rpc,
        {"app": "rocketreach", "action": "person_lookup", "arguments": {"id": "101"}},
    )

    assert searched["response"] == {"profiles": [{"id": 101, "name": "Ada Lovelace"}]}
    shown = card["app_action"]
    # Its balance is in its account read, which holds the raw API key: never asked.
    assert (shown["estimated_credits"], shown["balance"]) == (1.0, None)
    assert [tool for tool, _ in rocketreach.tool_calls] == ["person_search"]


def test_anymail_finder_signs_in_without_a_refresh_token_and_asks_to_reconnect_once_it_runs_out(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    clock: MovableClock,
) -> None:
    fake = fake_prospecting_apps["anymailfinder"]
    fake.add_tool("get_account_info", {"credits_left": 40, "email": "priya@acme.com"})
    connect_app(rpc, browser, fake, PRIYA)
    [registration] = fake.registrations
    clock.now += timedelta(days=366)
    fake.requests.clear()

    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "anymailfinder", "action": "get_account_info"}
    )

    # It grants no refresh token, so Atlas asked for none.
    assert registration.body["grant_types"] == ["authorization_code"]
    assert "Anymail Finder no longer accepts Atlas's sign-in" in result["error"]
    assert fake.requests == []
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"
