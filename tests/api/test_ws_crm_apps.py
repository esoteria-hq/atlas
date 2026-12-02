"""Attio, Close, folk and Streak, the CRMs that sign in through their MCP servers: each on the CRM
shelf, signing in on its own page as its live metadata lays it out with the scopes its entry asks;
a change the rep asks for in one runs at once and Atlas gives back the app's answer as it came
(Attio's in TOON); each one's reads run at once and anything else it lists is a change; and each
one's documented deletes, merges, member and permission tools are refused by name with nothing
sent."""

from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app, query, start
from tests.api.rpc import Rpc
from tests.api.source_observations import expected_source
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.mcp_vendors import serve_attio_tools, serve_close_tools

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")


@pytest.fixture
def attio(rpc: Rpc, browser: TestClient, fake_crm_apps: dict[str, FakeMcpVendor]) -> FakeMcpVendor:
    """Priya's Attio, connected, its server listing some of Attio's tools; its requests start
    empty after."""
    fake = fake_crm_apps["attio"]
    serve_attio_tools(fake)
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


NOTE_ON_PRIYA = {
    "app": "attio",
    "action": "create-note",
    "arguments": {
        "parent_object": "people",
        "parent_record_id": "rec_42",
        "title": "Pilot in May",
        "content": "Priya wants the pilot to start in May.",
    },
}


def test_a_note_the_rep_asks_for_in_attio_is_added_at_once_and_attios_answer_comes_back_as_it_came(
    fake_openai: FakeOpenAI, rpc: Rpc, attio: FakeMcpVendor
) -> None:
    result, step = run_tool(fake_openai, rpc, "RunAppAction", NOTE_ON_PRIYA)

    # It ran on its receipt: what the app answered comes back with the receipt's own fields.
    assert {key: result[key] for key in ("message", "source", "response")} == {
        "message": "Done: create-note in Attio (Your Attio account).",
        "source": expected_source(rpc, "attio", "Your Attio account", "create-note"),
        # Attio answers in TOON, not JSON: its words come back as they are.
        "response": {
            "text": "note:\n  note_id: note_7\n  parent_record_id: rec_42\n  title: Pilot in May"
        },
    }
    assert attio.tool_calls == [("create-note", NOTE_ON_PRIYA["arguments"])]
    assert step["ok"] is True


@pytest.mark.parametrize(
    ("app", "page", "scopes", "account"),
    [
        # Attio asks the three scopes its metadata lists; its `whoami` answers in TOON, so the
        # connection is the rep's one Attio account.
        ("attio", "https://app.attio.com/oidc/authorize", "mcp offline_access openid", ""),
        # Close's updates exist only at its destructive level.
        (
            "close",
            "https://app.close.com/oauth2/authorize/",
            "mcp.write_destructive offline_access",
            "",
        ),
        ("folk", "https://app.folk.app/oauth/authorize", "openid offline_access", "priya@acme.com"),
        # Streak's sign-in server is its MCP address, and it names no scopes.
        ("streak", "https://api.streak.com/oauth2/start", None, ""),
    ],
)
def test_each_crm_signs_in_on_its_own_page_asking_its_scopes(
    rpc: Rpc,
    browser: TestClient,
    fake_crm_apps: dict[str, FakeMcpVendor],
    app: str,
    page: str,
    scopes: str | None,
    account: str,
) -> None:
    fake = fake_crm_apps[app]

    url = start(rpc, app)
    code = fake.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == page
    assert query(url).get("scope") == scopes
    assert query(url)["resource"] == fake.vendor.mcp_url
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["state"]) == (app, "connected")
    assert connection["address"] == account


# Each app's documented tools that delete, merge, or touch members or permissions
# (docs.attio.com/mcp/overview, developer.close.com/mcp/tools, developer.folk.app/mcp/tools,
# 2026-10-12), plus voice-agent changes, broad automation and unsolicited feedback.
NEVER_RUN = [
    ("attio", "Attio", "merge-records"),
    ("attio", "Attio", "delete-comment"),
    ("attio", "Attio", "delete-task"),
    ("close", "Close", "delete_lead"),
    ("close", "Close", "delete_opportunity"),
    ("close", "Close", "delete_contact"),
    ("close", "Close", "delete_pipeline"),
    ("close", "Close", "list_roles"),
    ("close", "Close", "get_billing_summary"),
    ("close", "Close", "schedule_voice_agent_call"),
    ("close", "Close", "create_workflow"),
    ("folk", "folk", "folk_add_group_member"),
    ("folk", "folk", "folk_update_group_member_role"),
    ("folk", "folk", "folk_remove_group_member"),
    ("streak", "Streak", "feedback"),
]


@pytest.mark.parametrize(("app", "name", "action"), NEVER_RUN)
def test_each_crms_deletes_merges_members_and_permissions_are_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_crm_apps: dict[str, FakeMcpVendor],
    app: str,
    name: str,
    action: str,
) -> None:
    result, step = run_tool(fake_openai, rpc, "RunAppAction", {"app": app, "action": action})

    assert result == {
        "error": f"Atlas never runs {name}'s {action}. Tell the user they can do it in {name}"
        " themselves."
    }
    assert step["ok"] is False
    assert all(fake.requests == [] for fake in fake_crm_apps.values())


@pytest.fixture
def close(rpc: Rpc, browser: TestClient, fake_crm_apps: dict[str, FakeMcpVendor]) -> FakeMcpVendor:
    """Priya's Close, connected, its server listing some of Close's tools."""
    fake = fake_crm_apps["close"]
    serve_close_tools(fake)
    connect_app(rpc, browser, fake, PRIYA)
    return fake


def test_close_exposes_record_updates_and_owner_reads_but_never_deletes(
    fake_openai: FakeOpenAI, rpc: Rpc, close: FakeMcpVendor
) -> None:
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "opportunity users", "app": "close"}
    )

    assert {found["action"]: found["runs"] for found in result["actions"]} == {
        "fetch_opportunity": "at once",
        "org_users": "at once",
        "update_opportunity": (
            "requested connected sales preparation runs after scope verification; "
            "other changes retain exact review"
        ),
    }


@pytest.mark.parametrize(
    ("app", "action", "reads"),
    [
        ("attio", "update-list", False),
        ("attio", "list-workspace-members", True),
        ("close", "org_users", True),
        ("close", "find_memberships", True),
        ("close", "create_call_task", False),
        ("close", "create_draft_email", False),
        ("folk", "folk_update_group", False),
    ],
)
def test_sales_directories_drafts_and_list_edits_are_discoverable(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_crm_apps: dict[str, FakeMcpVendor],
    app: str,
    action: str,
    reads: bool,
) -> None:
    vendor = fake_crm_apps[app]
    vendor.add_tool(action, {}, description="Approved sales operation")
    connect_app(rpc, browser, vendor, PRIYA)
    vendor.requests.clear()
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": app, "query": "approved sales operation"}
    )
    offered = next(a for a in result["actions"] if a["action"] == action)
    assert (offered["runs"] == "at once") is reads
    assert vendor.tool_calls == []


def test_moving_acme_to_negotiation_in_close_runs_at_once_and_closes_answer_comes_back(
    fake_openai: FakeOpenAI, rpc: Rpc, close: FakeMcpVendor
) -> None:
    close.requests.clear()
    move = {"opportunity_id": "oppo_1", "status_id": "stat_negotiation"}

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "Close", "action": "update_opportunity", "arguments": move},
    )

    # It ran on its receipt: what the app answered comes back with the receipt's own fields.
    assert {key: result[key] for key in ("message", "source", "response")} == {
        "message": "Done: update_opportunity in Close (Your Close account).",
        "source": expected_source(rpc, "close", "Your Close account", "update_opportunity"),
        "response": {"id": "oppo_1", "status_label": "Negotiation"},
    }
    assert close.tool_calls == [("update_opportunity", move)]


# HubSpot names its actions by their API paths, and says what each does in its description.
CREATE_CONTACT = (
    "crm_contacts__post-/crm/objects/2026-09/contacts_/crm/objects/2026-09-beta/{objectType}"
)


def test_a_change_named_by_its_api_path_is_listed_by_what_its_app_says_it_does(
    fake_openai: FakeOpenAI, rpc: Rpc, attio: FakeMcpVendor
) -> None:
    # Such a card, its row and the card list read "Run crm contacts post /crm/objects/…" and
    # "Ask one of your apps" (ESO-524).
    attio.add_tool(
        CREATE_CONTACT,
        {"id": "101"},
        description="Create a contact",
        input_schema={"type": "object", "properties": {"email": {"type": "string"}}},
    )
    [attios] = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == "attio"]
    rpc.call(
        "permission_levels.set",
        {"connection_id": attios["id"], "action": CREATE_CONTACT, "level": "needs_approval"},
    )
    add_sam = {"app": "attio", "action": CREATE_CONTACT, "arguments": {"email": "sam@acme.com"}}
    fake_openai.reply(ToolCall("RunAppAction", add_sam, call_id="call-1"))
    fake_openai.reply("Ready for your yes.")
    rpc.submit(rpc.call("session.create")["session_id"], "Add sam@acme.com to Attio")

    [card] = rpc.call("approval.list")["cards"]
    assert card["summary"] == "Create a contact in Attio"
    assert card["heading"] == "Allow Atlas to create a contact in Attio?"
    assert card["row_title"] == "Create a contact in Attio"
    assert attio.tool_calls == []
