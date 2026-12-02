"""RunAppAction, the shared call into the rep's connected apps of the apps table: a free read runs
at once and gives back the app's answer, a change the rep asked for (a free change the app's sheet
lists, or on a CRM any action it doesn't list) runs at once, but never in Compose, nor in a
subagent a Compose press starts; what the app never offers is refused in words with nothing sent
(what spends credits waits on a cost card: `test_ws_app_cost_cards.py`; what launches, on a launch
card: `test_ws_app_launch_cards.py`); the app's refusals, limits and a lost sign-in come back in
words; with several connections to the app, the call asks which."""

import json
import time
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from atlas.tools.registry import definitions
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Rpc
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.mcp_vendors import serve_hunter_tools
from tests.waits import HANG_GUARD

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


def call(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[Json, Json]:
    return run_tool(fake_openai, rpc, "RunAppAction", arguments)


def test_a_free_read_runs_at_once_and_hunters_answer_comes_back(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    result, step = call(
        fake_openai,
        rpc,
        {"app": "Hunter", "action": "List-Leads-Lists", "arguments": {"limit": 1}},
    )

    assert result["message"] == "Called List-Leads-Lists in Hunter (priya@acme.com)."
    assert result["response"] == {
        "data": {"leads_lists": [{"id": 1, "name": "Acme accounts", "leads_count": 42}]},
        "meta": {"total": 2},
    }
    assert hunter.tool_calls == [("List-Leads-Lists", {"limit": 1})]
    assert step["ok"] is True


def test_a_long_answer_comes_back_as_its_start_and_end_and_is_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    leads = [{"id": n, "email": f"lead{n}@acme.com"} for n in range(2_000)]
    hunter.add_tool("List-Leads", {"data": {"leads": leads}})

    result, _ = call(fake_openai, rpc, {"app": "hunter", "action": "List-Leads"})

    assert "response" not in result
    cut = result["response_cut"]
    assert cut.startswith('{\n "data": {\n  "leads": [\n')
    assert len(cut) <= 30_100
    assert result["saved_as"].startswith("saved/hunter-list-leads-")
    assert result["message"].startswith("The answer is long: its start and end are here.")


@pytest.mark.parametrize(
    ("action", "refused"),
    [
        (
            "Delete-Lead",
            "Atlas never runs excluded destructive, purchasing, credential or administrative"
            " actions, so it won't run Hunter's Delete-Lead. Tell the"
            " user they can do it in Hunter themselves.",
        ),
        (
            "Regenerate-API-Key",
            "Atlas never runs excluded destructive, purchasing, credential or administrative"
            " actions, so it won't run Hunter's Regenerate-API-Key."
            " Tell the user they can do it in Hunter themselves.",
        ),
    ],
)
def test_what_hunter_never_offers_is_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, action: str, refused: str
) -> None:
    result, step = call(fake_openai, rpc, {"app": "hunter", "action": action})

    assert result == {"error": refused}
    assert step["ok"] is False
    assert hunter.requests == []


def test_an_action_hunter_doesnt_have_points_at_search_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    result, _ = call(fake_openai, rpc, {"app": "hunter", "action": "List-Everything"})

    assert result == {
        "error": "Hunter has no action List-Everything. Find one with SearchAppActions."
    }
    assert hunter.tool_calls == []


def test_an_app_atlas_doesnt_know_names_those_it_does(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = call(fake_openai, rpc, {"app": "Snov", "action": "List-Leads"})

    assert result == {
        "error": "No app is called Snov. The apps: Attio, Close, folk, Streak, Copper, Nutshell,"
        " Hunter, Prospeo, RocketReach, Anymail Finder, Findymail, SignalHire, Tomba, Icypeas,"
        " TheirStack, Store Leads, Coresignal, n8n, Calendly, Dropbox, Gamma, Canva, Miro,"
        " Atlassian, Asana, monday.com, ClickUp, Todoist, Airtable, Firecrawl, Mailgun, Exa,"
        " Apify, Bright Data, Microsoft Dataverse, AgentMail, Glean, Twilio,"
        " WhatsApp Business, Zoho CRM, Zoho Desk, Apollo, Clay, HubSpot,"
        " Salesforce, Pipedrive, Instantly, GitHub."
    }


@pytest.mark.parametrize(
    ("named", "tools"),
    [
        ("Linear", {"SearchLinear", "ReadLinearIssue", "CreateLinearIssue"}),
        ("linkedin", {"ReadLinkedInProfile", "ReadLinkedInCompany"}),
    ],
)
def test_an_app_atlas_has_its_own_tools_for_names_those_tools(
    fake_openai: FakeOpenAI, rpc: Rpc, named: str, tools: set[str]
) -> None:
    searched, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": "issues", "app": named})
    ran, _ = call(fake_openai, rpc, {"app": named, "action": "List-Issues"})

    for result in (searched, ran):
        error = result["error"]
        assert "No app is called" not in error
        assert error.startswith(f"{named} isn't one of the apps: Atlas works in it with its own")
        assert all(tool in error for tool in tools)


def test_hunter_not_connected_says_where_to_connect_it(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = call(fake_openai, rpc, {"app": "hunter", "action": "List-Leads"})

    assert result == {
        "error": "Hunter isn't connected. Ask the user to connect it on the Connectors page,"
        " under Find people."
    }


def test_with_two_hunter_connections_the_call_asks_which_unless_one_is_named(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, hunter: FakeMcpVendor
) -> None:
    connect_app(rpc, browser, hunter, VendorUser("sam@acme.com", name="Sam Lee", team="2002"))
    priya, sam = rpc.call("connection.list")["connections"]
    hunter.requests.clear()

    unnamed, _ = call(fake_openai, rpc, {"app": "hunter", "action": "Get-Account-Details"})
    by_account, _ = call(
        fake_openai,
        rpc,
        {"app": "hunter", "action": "Get-Account-Details", "connection": "Sam@Acme.com"},
    )
    by_id, _ = call(
        fake_openai,
        rpc,
        {"app": "hunter", "action": "Get-Account-Details", "connection": priya["id"]},
    )
    as_listed, _ = call(
        fake_openai,
        rpc,
        {
            "app": "hunter",
            "action": "Get-Account-Details",
            "connection": f"sam@acme.com ({sam['id']})",
        },
    )

    assert unnamed == {
        "error": "The user has 2 Hunter connections. Ask which, then name it as connection:"
        f" priya@acme.com ({priya['id']}), sam@acme.com ({sam['id']})."
    }
    assert by_account["response"]["data"]["email"] == "sam@acme.com"
    assert by_id["response"]["data"]["email"] == "priya@acme.com"
    assert as_listed["response"]["data"]["email"] == "sam@acme.com"
    assert hunter.tool_calls == [("Get-Account-Details", {})] * 3


def test_two_hunter_teams_of_one_address_are_named_by_id(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, hunter: FakeMcpVendor
) -> None:
    connect_app(rpc, browser, hunter, VendorUser("priya@acme.com", name="Priya Rao", team="2002"))
    first, second = rpc.call("connection.list")["connections"]

    result, _ = call(
        fake_openai,
        rpc,
        {"app": "hunter", "action": "Get-Account-Details", "connection": "priya@acme.com"},
    )

    assert result == {
        "error": "Several Hunter connections are priya@acme.com; name one by id:"
        f" priya@acme.com ({first['id']}), priya@acme.com ({second['id']})."
    }


def test_the_search_names_each_connection_when_the_rep_has_several(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, hunter: FakeMcpVendor
) -> None:
    connect_app(rpc, browser, hunter, VendorUser("sam@acme.com", name="Sam Lee", team="2002"))
    priya, sam = rpc.call("connection.list")["connections"]

    result, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": "leads lists"})

    assert result["connections"] == {
        "hunter": [
            {"connection": priya["id"], "account": "priya@acme.com"},
            {"connection": sam["id"], "account": "sam@acme.com"},
        ]
    }
    assert [a["action"] for a in result["actions"]].count("List-Leads-Lists") == 1


def test_hunter_refusing_comes_back_in_hunters_words(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.fail("Get-Leads-List", "This leads list doesn't exist or you can't access it.")

    result, step = call(
        fake_openai, rpc, {"app": "hunter", "action": "Get-Leads-List", "arguments": {"id": "7"}}
    )

    assert result == {"error": "Hunter said: This leads list doesn't exist or you can't access it."}
    assert step["ok"] is False


def test_hunter_limiting_atlas_says_when_to_try_again(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, waits: list[float]
) -> None:
    hunter.limit("List-Leads", retry_after=600)

    result, _ = call(fake_openai, rpc, {"app": "hunter", "action": "List-Leads"})

    assert result == {
        "error": "Hunter says Atlas is asking too often. Try again in about 10 minutes."
    }
    assert waits == []


def test_a_lost_hunter_sign_in_marks_the_connection_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.expire_access(PRIYA.email)
    hunter.refuse_refreshes(PRIYA.email)

    result, _ = call(fake_openai, rpc, {"app": "hunter", "action": "List-Leads"})

    assert result["error"].startswith("priya@acme.com needs reconnecting:")
    assert result["error"].endswith("Ask the user to press Reconnect on the Connectors page.")
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"
    assert hunter.tool_calls == []


def press(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> Json:
    """A Compose press in which the model calls `tool` once: what it gave back to the model."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="press-1"))
    fake_openai.reply("Done.")
    rpc.call("compose.submit", {"instruction": "Save Anna as a lead", "screen": {}})
    rpc.events_until_complete()
    # A press soon after another continues its session, whose earlier calls come first.
    *_, output = (
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "press-1" and item["type"] == "function_call_output"
    )
    return json.loads(output["output"])


CREATE_ANNA = {"app": "hunter", "action": "Create-Lead", "arguments": {"email": "anna@werk1.de"}}


def test_a_free_change_the_user_asked_for_runs_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    result, step = call(fake_openai, rpc, CREATE_ANNA)

    assert result["message"] == "Done: Create-Lead in Hunter (priya@acme.com)."
    assert result["response"] == {"data": {"id": 10}}
    assert hunter.tool_calls == [("Create-Lead", {"email": "anna@werk1.de"})]
    assert step["ok"] is True


def test_a_change_card_reads_a_record_by_the_name_the_apps_own_read_gives_it(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    """The work never read lead 9, so the card reads it once through Hunter's free Get-Lead;
    the call stays exactly as it runs."""
    hunter.add_tool(
        "Get-Lead",
        {"data": {"id": 9, "email": "anna@werk1.de", "first_name": "Anna", "last_name": "Weber"}},
        description="Get one lead of your Hunter account.",
        input_schema={"type": "object", "properties": {"id": {"type": "integer"}}},
    )
    hunter.add_tool(
        "Update-Lead",
        {"data": {"id": 9}},
        description="Update a lead of your Hunter account.",
        input_schema={
            "type": "object",
            "properties": {"id": {"type": "integer"}, "position": {"type": "string"}},
        },
    )
    update = {"app": "hunter", "action": "Update-Lead", "arguments": {"id": 9, "position": "CFO"}}

    routine_id = rpc.call(
        "routine.save",
        {
            "name": "Hunter titles",
            "instruction": "Keep the Hunter leads' positions current.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    # The user keeps Hunter's lead updates on their cards, so the change waits on its card.
    hunters = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == "hunter"]
    rpc.call(
        "permission_levels.set",
        {"connection_id": hunters[0]["id"], "action": "Update-Lead", "level": "needs_approval"},
    )
    fake_openai.reply(ToolCall("RunAppAction", update, call_id="call-1"))
    fake_openai.reply("Ready for your yes.")

    rpc.call("routine.run", {"routine_id": routine_id})
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("approval.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [card] = rpc.call("approval.list")["cards"]
    lines = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
    assert lines["Id"] == "Anna Weber"
    assert hunter.tool_calls == [("Get-Lead", {"id": 9})]


def test_compose_runs_a_free_read_and_refuses_a_change_in_words(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    read = press(fake_openai, rpc, "RunAppAction", {"app": "hunter", "action": "Email-Count"})
    change = press(fake_openai, rpc, "RunAppAction", CREATE_ANNA)

    assert read["response"] == {"data": {"total": 81, "personal_emails": 3, "generic_emails": 5}}
    # Refused as not run, naming what it would do, with chat as the way to it.
    assert change["error"].startswith("Not run: Create-Lead would change something in Hunter")
    assert "Atlas's chat" in change["error"]
    assert hunter.tool_calls == [("Email-Count", {})]


def test_a_compose_press_starts_no_subagent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    # A press does its own work (toolsets._DELEGATES): a Task call is refused, and nothing a
    # Subagent could change happens.
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Save Anna"},
            call_id="task-1",
        )
    )
    fake_openai.reply("Done.")
    rpc.call("compose.submit", {"instruction": "Save Anna as a lead", "screen": {}})
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline and not all(
        task["status"] == "completed" for task in rpc.call("task.list")["tasks"]
    ):
        time.sleep(0.05)

    *_, output = (
        item
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == "task-1" and item["type"] == "function_call_output"
    )
    assert "error" in json.loads(output["output"])
    assert not any("Your assignment:" in prompt_sent(body) for body in fake_openai.requests)
    assert hunter.tool_calls == []


def test_compose_searches_only_what_reads(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    in_chat, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": "save a new lead"})
    in_compose = press(fake_openai, rpc, "SearchAppActions", {"query": "save a new lead"})

    assert "Create-Lead" in [a["action"] for a in in_chat["actions"]]
    assert "Create-Lead" not in [a["action"] for a in in_compose["actions"]]
    assert next(a for a in in_chat["actions"] if a["action"] == "Create-Lead")["runs"] == (
        "requested connected sales preparation runs after scope verification; "
        "other changes retain exact review"
    )


@pytest.fixture
def hunter_as_a_crm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hunter's entry on the CRM shelf, where an action its sheet doesn't list changes something
    rather than spending credits, as a CRM's do."""
    moved = tuple(replace(app, shelf="crm") if app.id == "hunter" else app for app in apps.APPS)
    monkeypatch.setattr(apps, "APPS", moved)


TAG_ANNA = {"app": "hunter", "action": "Tag-Lead", "arguments": {"id": "9", "tag": "Berlin"}}


@pytest.mark.usefixtures("hunter_as_a_crm")
def test_on_a_crm_an_action_the_sheet_doesnt_list_is_a_change_that_runs_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool("Tag-Lead", {"data": {"tagged": True}})

    result, _ = call(fake_openai, rpc, TAG_ANNA)

    assert result["message"] == "Done: Tag-Lead in Hunter (priya@acme.com)."
    assert hunter.tool_calls == [("Tag-Lead", {"id": "9", "tag": "Berlin"})]


def test_on_find_people_an_action_the_sheet_doesnt_list_spends_credits_on_a_card(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool("Tag-Lead", {"data": {"tagged": True}})

    result, _ = call(fake_openai, rpc, TAG_ANNA)

    assert result["message"].startswith("Proposed: running Tag-Lead in Hunter (its cost unknown")
    assert hunter.tool_calls == [("Get-Account-Details", {})]


@pytest.mark.parametrize("toolset", ["chat", "compose", "proactive", "child"])
def test_chat_compose_routines_and_subagents_offer_both_tools(toolset: str) -> None:
    offered = {tool["name"] for tool in definitions(toolset)}

    assert {"SearchAppActions", "RunAppAction"} <= offered
