"""The 13 apps reached through their own MCP servers (`.scratch/vendor-mcp-apps/spec.md`): each
switched on signs in on its own page as its live metadata lays it out, naming the resource its
metadata names (Calendly's and Miro's with a closing slash, Airtable's and Gamma's their host);
Asana's as Esoteria's app, which its server alone knows, its secret never kept in the profile;
Dropbox's as Esoteria's app too, asking to stay signed in so its short tokens refresh, and signed
out by its access token as bearer; Canva's as Esoteria's app at its Developer Portal address, each
of its refresh tokens working once;
Atlassian's server is asked for every tool by name; Todoist says who signed in; Gamma's sharing
options are never offered or sent; each one's deletes, admin and the rest of its never-list are
refused by name with nothing sent; and the two switched off can't be connected."""

import json
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations.tokens import read_private
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app, query, start
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.vendor_mcp_apps import (
    ASANA_CLIENT,
    CANVA_CLIENT,
    DROPBOX_CLIENT,
    serve_gamma_tools,
)

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")


@pytest.mark.parametrize(
    ("app", "page", "scopes", "resource"),
    [
        # Atlassian's v2 server, asked only Jira's and Confluence's reads, writes and searches.
        (
            "atlassian",
            "https://auth.atlassian.com/authorize",
            "read:me read:account offline_access read:jira:agent-interface"
            " write:jira:agent-interface search:jira:agent-interface"
            " read:confluence:agent-interface write:confluence:agent-interface"
            " search:confluence:agent-interface",
            "https://mcp.atlassian.com/v2/mcp",
        ),
        ("asana", "https://app.asana.com/-/oauth_authorize", None, "https://mcp.asana.com/v2/mcp"),
        (
            "monday",
            "https://auth.monday.com/oauth2/authorize",
            None,
            "https://mcp.monday.com/mcp",
        ),
        ("clickup", "https://mcp.clickup.com/oauth/authorize", "read write", None),
        ("todoist", "https://todoist.com/oauth/authorize", "data:read_write", None),
        (
            "airtable",
            "https://airtable.com/oauth2/v1/authorize",
            "data.records:read data.records:write schema.bases:read schema.bases:write"
            " data.recordComments:read data.recordComments:write workspacesAndBases:read",
            "https://mcp.airtable.com",
        ),
        ("calendly", "https://calendly.com/oauth/authorize", None, "https://mcp.calendly.com/"),
        (
            "dropbox",
            "https://www.dropbox.com/oauth2/authorize",
            "account_info.read files.metadata.read files.metadata.write files.content.read"
            " files.content.write sharing.read file_requests.read",
            None,
        ),
        ("gamma", "https://auth.gamma.app/oauth/authorize", "generate", "https://mcp.gamma.app"),
        (
            "canva",
            "https://www.canva.com/api/oauth/authorize",
            "profile:read design:meta:read design:content:write design:content:read folder:read"
            " folder:write brandtemplate:content:read brandtemplate:meta:read comment:write"
            " comment:read asset:read asset:write brandkit:read help:answers:read",
            None,
        ),
        ("miro", "https://mcp.miro.com/authorize", "boards:read boards:write", None),
    ],
)
def test_each_app_signs_in_on_its_own_page_asking_its_scopes_for_the_resource_it_names(
    rpc: Rpc,
    browser: TestClient,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    app: str,
    page: str,
    scopes: str | None,
    resource: str | None,
) -> None:
    fake = fake_vendor_mcp_apps[app]

    url = start(rpc, app)
    code = fake.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == page
    assert query(url).get("scope") == scopes
    assert query(url)["resource"] == (resource or fake.vendor.mcp_url)
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["state"]) == (app, "connected")


def test_asana_signs_in_as_esoterias_app_registering_nothing_and_keeping_no_secret(
    rpc: Rpc, browser: TestClient, fake_vendor_mcp_apps: dict[str, FakeMcpVendor]
) -> None:
    asana = fake_vendor_mcp_apps["asana"]

    url = start(rpc, "asana")
    code = asana.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    client_id, secret = ASANA_CLIENT
    [exchange] = [r for r in asana.requests if r.form.get("grant_type") == "authorization_code"]
    assert query(url)["client_id"] == client_id
    assert asana.registrations == []
    assert (exchange.form["client_id"], exchange.form["client_secret"]) == (client_id, secret)
    kept = json.dumps(read_private(paths.sign_in_registration("asana")))
    assert client_id in kept and secret not in kept
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "connected"


def test_dropbox_signs_in_as_esoterias_app_asking_to_stay_signed_in_so_its_tokens_refresh(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    clock: MovableClock,
) -> None:
    dropbox = fake_vendor_mcp_apps["dropbox"]
    dropbox.add_tool("ListFolder", {"entries": [{"name": "Acme MSA.pdf"}]})

    url = start(rpc, "dropbox")
    code = dropbox.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})
    clock.now += timedelta(hours=5)
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "dropbox", "action": "ListFolder"}
    )

    client_id, secret = DROPBOX_CLIENT
    assert (query(url)["client_id"], query(url)["token_access_type"]) == (client_id, "offline")
    [refreshed] = dropbox.refreshes
    assert (refreshed.form["client_id"], refreshed.form["client_secret"]) == (client_id, secret)
    assert result["response"] == {"entries": [{"name": "Acme MSA.pdf"}]}


def test_removing_dropbox_signs_atlas_out_with_its_access_token_as_bearer_and_no_form(
    rpc: Rpc,
    browser: TestClient,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    caplog: pytest.LogCaptureFixture,
) -> None:
    dropbox = fake_vendor_mcp_apps["dropbox"]
    connect_app(rpc, browser, dropbox, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    revoke = "https://api.dropboxapi.com/2/auth/token/revoke"
    [revoked] = [r for r in dropbox.requests if str(r.url) == revoke]
    assert revoked.headers["authorization"].startswith("Bearer dropbox-access-")
    assert revoked.form == {}
    assert "sign Atlas out" not in caplog.text and "signing out of" not in caplog.text


def test_canva_signs_in_as_esoterias_app_and_keeps_each_refresh_token_it_is_given_for_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    clock: MovableClock,
) -> None:
    canva = fake_vendor_mcp_apps["canva"]
    canva.add_tool("search-designs", {"items": [{"title": "Acme pitch"}]})

    url = start(rpc, "canva")
    code = canva.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})
    results: list[dict[str, object]] = []
    for _ in range(2):
        clock.now += timedelta(hours=5)
        result, _ = run_tool(
            fake_openai, rpc, "RunAppAction", {"app": "canva", "action": "search-designs"}
        )
        results.append(result)

    client_id, secret = CANVA_CLIENT
    assert query(url)["client_id"] == client_id
    assert canva.registrations == []
    first, second = canva.refreshes
    assert first.form["refresh_token"] != second.form["refresh_token"]
    assert (second.form["client_id"], second.form["client_secret"]) == (client_id, secret)
    assert [r["response"] for r in results] == [{"items": [{"title": "Acme pitch"}]}] * 2
    assert secret not in json.dumps(read_private(paths.sign_in_registration("canva")))


def test_atlassians_tools_are_asked_for_by_name_rather_than_through_its_run_anything_tools(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
) -> None:
    atlassian = fake_vendor_mcp_apps["atlassian"]
    atlassian.add_tool("searchJiraIssuesUsingJql", {"issues": [{"key": "ACME-12"}]})
    atlassian.add_tool("executeWrite", {"ok": True})
    connect_app(rpc, browser, atlassian, PRIYA)
    atlassian.requests.clear()

    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "jira issues", "app": "atlassian"}
    )

    assert [found["action"] for found in result["actions"]] == ["searchJiraIssuesUsingJql"]
    assert {str(r.url) for r in atlassian.mcp_requests} == {
        "https://mcp.atlassian.com/v2/mcp?tools=all"
    }


def test_todoist_says_who_signed_in(
    rpc: Rpc, browser: TestClient, fake_vendor_mcp_apps: dict[str, FakeMcpVendor]
) -> None:
    connect_app(rpc, browser, fake_vendor_mcp_apps["todoist"], PRIYA)

    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["address"], connection["name"]) == ("priya@acme.com", "Priya Rao")


@pytest.fixture
def todoist(
    rpc: Rpc, browser: TestClient, fake_vendor_mcp_apps: dict[str, FakeMcpVendor]
) -> FakeMcpVendor:
    """Priya's Todoist, connected, its server listing a read and a change of Todoist's."""
    fake = fake_vendor_mcp_apps["todoist"]
    fake.add_tool("find-tasks", {"tasks": [{"id": "t_9", "content": "Send Acme the deck"}]})
    fake.add_tool("add-tasks", {"tasks": [{"id": "t_10", "content": "Call Priya"}]})
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


def test_a_todoist_read_runs_at_once_and_its_change_waits_on_the_usual_gate(
    fake_openai: FakeOpenAI, rpc: Rpc, todoist: FakeMcpVendor
) -> None:
    found, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": "tasks", "app": "todoist"})
    read, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "todoist", "action": "find-tasks", "arguments": {}},
    )

    assert {action["action"]: action["runs"] for action in found["actions"]} == {
        "find-tasks": "at once",
        "add-tasks": (
            "requested connected sales preparation runs after scope verification; "
            "other changes retain exact review"
        ),
    }
    assert read["response"] == {"tasks": [{"id": "t_9", "content": "Send Acme the deck"}]}
    assert todoist.tool_calls == [("find-tasks", {})]


@pytest.fixture
def gamma(
    rpc: Rpc, browser: TestClient, fake_vendor_mcp_apps: dict[str, FakeMcpVendor]
) -> FakeMcpVendor:
    """Priya's Gamma, connected, its server listing its generate and a read."""
    fake = fake_vendor_mcp_apps["gamma"]
    serve_gamma_tools(fake)
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


def test_gammas_generate_spends_credits_and_is_offered_without_its_sharing_options(
    fake_openai: FakeOpenAI, rpc: Rpc, gamma: FakeMcpVendor
) -> None:
    result, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "generate", "app": "gamma"}
    )

    [generate] = [found for found in result["actions"] if found["action"] == "generate"]
    assert generate["runs"].startswith(
        "requested lookup, enrichment and research use connected-tool credits"
    )
    assert set(generate["input_schema"]["properties"]) == {"inputText", "numCards"}


def test_a_gamma_call_with_sharing_options_is_refused_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, gamma: FakeMcpVendor
) -> None:
    emailed = {
        "inputText": "Acme pilot deck",
        "sharingOptions": {"emailOptions": {"recipients": ["cfo@acme.com"], "access": "view"}},
    }

    result, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "gamma", "action": "generate", "arguments": emailed},
    )

    assert result == {
        "error": "Atlas never sends Gamma's sharingOptions. Tell the user they can set it in"
        " Gamma themselves."
    }
    assert step["ok"] is False
    assert gamma.requests == []
    assert rpc.call("approval.list")["cards"] == []


# Each app's tools that delete, archive, administer, reach everyone, run anything by name, or
# spend credits it isn't asked for (`.scratch/vendor-mcp-apps/research/`, 2026-10-15).
NEVER_RUN = [
    ("atlassian", "Atlassian", "deleteJiraIssue"),
    ("atlassian", "Atlassian", "executeDestructive"),
    ("atlassian", "Atlassian", "enableConfluencePublicLink"),
    ("atlassian", "Atlassian", "setConfluenceContentRestrictionState"),
    ("atlassian", "Atlassian", "createConfluenceInfographicForPage"),
    ("asana", "Asana", "delete_task"),
    ("asana", "Asana", "get_users"),
    ("monday", "monday.com", "all_monday_api"),
    ("monday", "monday.com", "create_notification"),
    ("monday", "monday.com", "undo_action"),
    ("clickup", "ClickUp", "clickup_merge_tasks"),
    ("clickup", "ClickUp", "clickup_execute_operator"),
    ("todoist", "Todoist", "delete-object"),
    ("todoist", "Todoist", "project-move"),
    ("airtable", "Airtable", "delete_table"),
    ("airtable", "Airtable", "submit_form"),
    ("calendly", "Calendly", "meetings-cancel_event"),
    ("calendly", "Calendly", "organizations-create_organization_invitation"),
]


@pytest.mark.parametrize(("app", "name", "action"), NEVER_RUN)
def test_each_apps_deletes_admin_and_run_anything_tools_are_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    app: str,
    name: str,
    action: str,
) -> None:
    result, step = run_tool(fake_openai, rpc, "RunAppAction", {"app": app, "action": action})

    # A name that says it deletes is refused in Atlas's words for every app; the rest by the
    # app's own never-list.
    assert "Atlas never" in result["error"] and f"{name}'s {action}" in result["error"]
    assert result["error"].endswith(f"Tell the user they can do it in {name} themselves.")
    assert step["ok"] is False
    assert all(fake.requests == [] for fake in fake_vendor_mcp_apps.values())


@pytest.mark.parametrize(
    ("app", "name"),
    [
        ("fireflies", "Fireflies"),
        ("intercom", "Intercom"),
    ],
)
def test_the_two_apps_whose_vendors_havent_let_atlas_in_are_off_the_page_and_cant_connect(
    rpc: Rpc, app: str, name: str
) -> None:
    listed = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        start(rpc, app)

    assert app not in listed
    assert refused.value.message == (
        f"Atlas can't connect {name} until {name} allows apps like Atlas to use it."
    )
