"""SearchAppActions, the shared search over what the rep's connected apps of the apps table can do:
an MCP app's actions are its server's tool list, refreshed hourly or after reconnect, each answered
with the app, the action, the vendor's words about it cut short, its input schema and how it
runs; one search covers every connected app unless it names one; the app's rules decide what is
offered at all."""

import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.mcp_vendors import serve_attio_tools, serve_hunter_tools

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")


@pytest.fixture
def hunter(rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor) -> FakeMcpVendor:
    """Priya's Hunter, connected, its server listing some of Hunter's tools; its requests start
    empty after."""
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, PRIYA)
    fake_hunter.requests.clear()
    return fake_hunter


def search(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> Json:
    return run_tool(fake_openai, rpc, "SearchAppActions", arguments)[0]


def test_search_answers_hunters_free_read_for_the_reps_words_with_how_to_call_it(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    result = search(fake_openai, rpc, {"query": "show my leads lists"})

    assert result["actions"][0] == {
        "app": "hunter",
        "action": "List-Leads-Lists",
        "about": "List all the leads lists of your Hunter account, with how many leads each holds.",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "How many lists to return (max 100)."},
                "offset": {"type": "integer"},
            },
        },
        "runs": "at once",
    }
    assert [r.body["method"] for r in hunter.mcp_requests] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
    ]


def test_hunters_tool_list_is_kept_an_hour_and_a_tool_it_adds_later_then_appears_by_itself(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, clock: MovableClock
) -> None:
    search(fake_openai, rpc, {"query": "leads lists"})
    hunter.add_tool("List-Sequences", {"data": []}, description="List your email sequences.")
    hunter.add_tool("Delete-Sequence", {}, description="Delete one of your email sequences.")

    clock.now += timedelta(minutes=59)
    within = search(fake_openai, rpc, {"query": "my sequences"})
    clock.now += timedelta(minutes=2)
    after = search(fake_openai, rpc, {"query": "my sequences"})

    assert [a["action"] for a in within["actions"]] == []
    assert [a["action"] for a in after["actions"]] == ["List-Sequences"]
    assert len(hunter.list_requests) == 2


def test_reconnecting_an_app_makes_its_new_actions_available_immediately(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    hunter: FakeMcpVendor,
    clock: MovableClock,
) -> None:
    search(fake_openai, rpc, {"query": "leads lists", "app": "hunter"})
    hunter.add_tool("List-Sequences", {"data": []}, description="List your email sequences.")

    clock.now += timedelta(seconds=1)
    connect_app(rpc, browser, hunter, PRIYA)
    result = search(fake_openai, rpc, {"query": "my sequences", "app": "hunter"})

    assert [action["action"] for action in result["actions"]] == ["List-Sequences"]


def test_search_explains_requested_credit_use_and_omits_refused_actions(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool("Create-API-Key", {}, description="Create a new API key for your account.")

    result = search(
        fake_openai,
        rpc,
        {"query": "find priya's email at acme domain search, delete or push leads, api keys"},
    )

    offered = {a["action"]: a for a in result["actions"]}
    assert "List-Leads" in offered
    requested_credit_use = (
        "requested lookup, enrichment and research use connected-tool credits after scope "
        "verification; other work retains exact review"
    )
    assert (offered["Email-Finder"]["runs"], offered["Email-Finder"]["costs"]) == (
        requested_credit_use,
        "1 credit, only when Hunter finds something",
    )
    assert offered["Domain-Search"]["costs"] == (
        "1 credit for each 10 (or part of 10) of limit, only when Hunter finds something"
    )
    never = ("Delete-Lead", "Create-API-Key")
    assert "Push-Leads-To-CRM" in offered
    assert not any(name in json.dumps(result) for name in never)


def test_one_search_finds_actions_of_two_connected_apps_and_naming_one_finds_only_its(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    hunter: FakeMcpVendor,
    fake_crm_apps: dict[str, FakeMcpVendor],
) -> None:
    attio = fake_crm_apps["attio"]
    serve_attio_tools(attio)
    connect_app(rpc, browser, attio, PRIYA)

    both = search(fake_openai, rpc, {"query": "search records and list leads"})
    attio_only = search(
        fake_openai, rpc, {"query": "search records and list leads", "app": "Attio"}
    )

    found = {(a["app"], a["action"]) for a in both["actions"]}
    assert {("attio", "search-records"), ("hunter", "List-Leads")} <= found
    assert {a["app"] for a in attio_only["actions"]} == {"attio"}
    assert ("attio", "search-records") in {(a["app"], a["action"]) for a in attio_only["actions"]}


def test_an_action_hunters_sheet_doesnt_list_runs_on_a_card_whose_cost_is_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool("Find-People", {}, description="Find people at a company by their role.")

    result = search(fake_openai, rpc, {"query": "find people", "app": "hunter"})

    found = next(a for a in result["actions"] if a["action"] == "Find-People")
    assert found["costs"] == "unknown: Atlas has no figure for it"


def test_with_nothing_connected_the_search_names_the_apps_the_rep_could_connect(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hunter: FakeMcpVendor
) -> None:
    result = search(fake_openai, rpc, {"query": "find someone's email at a company"})

    assert result["actions"] == []
    could = {app["app"]: app for app in result["could_connect"]}
    # Attio's tile says it reads the emails on the rep's records, TheirStack's the companies.
    assert list(could) == [
        "attio",
        "hunter",
        "prospeo",
        "rocketreach",
        "anymailfinder",
        "findymail",
        "signalhire",
        "tomba",
        "icypeas",
        "theirstack",
        "mailgun",
        "agentmail",
    ]
    assert could["hunter"] == {
        "app": "hunter",
        "name": "Hunter",
        "shelf": "Find people",
        "reads": "people and their emails at a company, your leads and lists, and your credits",
    }
    assert result["message"] == (
        "No connected app does that; connecting Attio (on CRM), Hunter (on Find people), Prospeo"
        " (on Find people), RocketReach (on Find people), Anymail Finder (on Find people),"
        " Findymail (on Find people), SignalHire (on Find people), Tomba (on Find people), Icypeas"
        " (on Find people), TheirStack (on Research), Mailgun (on Outreach), AgentMail"
        " (on Outreach) on the Connectors page would. Tell the user so."
    )
    assert fake_hunter.requests == []


def test_when_no_app_does_it_the_search_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    result = search(fake_openai, rpc, {"query": "renew my passport"})

    assert result["actions"] == []
    assert "could_connect" not in result
    assert result["message"] == (
        "None of the user's connected apps does that, nor any other app Atlas can connect."
    )


def test_searching_one_app_the_rep_hasnt_connected_says_where_to_connect_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result = search(fake_openai, rpc, {"query": "my credits", "app": "Hunter"})

    assert result["actions"] == []
    assert [app["app"] for app in result["could_connect"]] == ["hunter"]


def test_a_long_tool_list_is_read_page_by_page_and_the_vendors_long_words_are_cut_short(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.list_page_size = 3
    rambling = "Get one lead of your Hunter account by its id. " + "It says a lot. " * 40
    hunter.add_tool("Get-Lead", {"data": {}}, description=rambling)

    result = search(fake_openai, rpc, {"query": "get one lead by its id"})

    about = next(a["about"] for a in result["actions"] if a["action"] == "Get-Lead")
    assert about.startswith("Get one lead of your Hunter account by its id. It says a lot.")
    assert len(about) == 300
    assert about.endswith("…")
    # Twelve tools, three a page.
    assert [r.body["params"].get("cursor") for r in hunter.list_requests] == [
        None,
        "page-2",
        "page-3",
        "page-4",
    ]


def test_a_lost_hunter_sign_in_is_named_under_problems_and_marked_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.expire_access(PRIYA.email)
    hunter.refuse_refreshes(PRIYA.email)

    result = search(fake_openai, rpc, {"query": "leads lists"})

    [problem] = result["problems"]
    assert (problem["app"], problem["connection"]) == ("hunter", "priya@acme.com")
    assert problem["problem"].startswith("priya@acme.com needs reconnecting:")
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"
    assert "could_connect" not in result
    assert result["message"].endswith("Some connections couldn't be read: see problems.")
