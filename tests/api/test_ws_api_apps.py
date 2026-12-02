"""The apps reached through their own APIs, Copper and Tomba, through the chat socket against a fake
REST vendor serving each app's committed catalogue: Copper signs in through the app Esoteria
registers with it, and its tile is unavailable until the key file holds that app's client; Tomba
registers itself at its own authorization server, naming no resource. The shared pair searches and
calls their catalogues' methods under the same rules as an MCP app's tools: a read and a change the
rep asked for run at once, with Copper's own header; a Tomba lookup waits on a cost card with its
balance; the never-list is hidden and refused by name; a call goes only to the app's own hosts;
and Tomba's account secret never reaches the model."""

import json
from dataclasses import replace
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from atlas.api.app import create_app
from atlas.apps import ApiRoute
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.source_observations import expected_source
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import ApiCall, FakeRestVendor
from tests.fakes.key_file import hold_clients

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="7001")


def query(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query))


def connect(rpc: Rpc, browser: TestClient, fake: FakeRestVendor, user: VendorUser) -> str:
    """Connect `user` as the rep does: Connect on the tile, Allow on the app's page, back to
    Atlas; the page the browser comes back to, as text."""
    url = rpc.call("connection.start", {"provider": fake.vendor.app})["url"]
    code = fake.sign_in(url, user)
    return browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]}).text


def listed_on_a_server(fake_openai: FakeOpenAI) -> dict[str, Json]:
    """The Connectors list of a server built from its key file, by connector."""
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        return {c["id"]: c for c in Rpc(socket).call("connector.list")["connectors"]}


def test_coppers_tile_is_unavailable_until_the_key_file_holds_esoterias_copper_client(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    without = listed_on_a_server(fake_openai)
    hold_clients(monkeypatch, "copper")
    held = listed_on_a_server(fake_openai)

    assert (without["copper"]["shelf"], without["copper"]["offered"]) == ("crm", False)
    assert held["copper"]["offered"] is True
    # Tomba needs no client of Esoteria's: each profile registers itself there.
    assert (without["tomba"]["shelf"], without["tomba"]["offered"]) == ("find_people", True)


def test_connecting_copper_without_esoterias_client_is_refused(fake_openai: FakeOpenAI) -> None:
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
        pytest.raises(RpcError) as refused,
    ):
        Rpc(socket).call("connection.start", {"provider": "copper"})

    assert "Copper isn't set up on this Atlas server yet." in str(refused.value)


def test_copper_signs_in_through_esoterias_app_and_says_who_signed_in(
    rpc: Rpc, browser: TestClient, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    copper = fake_api_apps["copper"]

    url = rpc.call("connection.start", {"provider": "copper"})["url"]
    code = copper.sign_in(url, PRIYA)
    page = browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    asked = query(url)
    assert url.startswith("https://app.copper.com/oauth/authorize?")
    assert (asked["client_id"], asked["scope"]) == ("esoterias-copper-client", "developer/v1/all")
    [exchange] = copper.token_requests
    assert exchange.form["client_secret"] == "esoterias-copper-secret"
    [me] = copper.called("getUser")
    assert me.path == {"id": "me"}
    assert "priya@acme.com is connected" in page.text
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "copper",
        "priya@acme.com",
        "Priya Rao",
    )


def test_tomba_registers_itself_signs_in_without_a_resource_and_refreshes_its_short_tokens(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_api_apps: dict[str, FakeRestVendor],
    clock: MovableClock,
) -> None:
    tomba = fake_api_apps["tomba"]

    url = rpc.call("connection.start", {"provider": "tomba"})["url"]
    code = tomba.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})
    clock.now += timedelta(minutes=20)
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "tomba", "action": "getLeads_lists"}
    )

    [registration] = tomba.registrations
    assert registration.body["token_endpoint_auth_method"] == "none"
    assert url.startswith("https://app.tomba.io/oauth/authorize?")
    assert query(url)["scope"] == "read search verify enrich leads"
    assert "resource" not in query(url)
    assert all("resource" not in request.form for request in tomba.token_requests)
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"]) == ("tomba", "priya@acme.com")
    assert len(tomba.refreshes) == 1
    assert result["message"] == "Called getLeads_lists in Tomba (priya@acme.com)."


@pytest.fixture
def copper(
    rpc: Rpc, browser: TestClient, fake_api_apps: dict[str, FakeRestVendor]
) -> FakeRestVendor:
    """Priya's Copper, connected; its requests start empty after."""
    fake = fake_api_apps["copper"]
    connect(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    fake.calls.clear()
    return fake


@pytest.fixture
def tomba(
    rpc: Rpc, browser: TestClient, fake_api_apps: dict[str, FakeRestVendor]
) -> FakeRestVendor:
    """Priya's Tomba, connected, with 120 search credits used; its requests start empty after."""
    fake = fake_api_apps["tomba"]
    connect(rpc, browser, fake, PRIYA)
    fake.used = 120
    fake.requests.clear()
    fake.calls.clear()
    return fake


def test_a_copper_search_runs_at_once_on_coppers_own_api_with_its_header(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    copper.answer("searchPeople", [{"id": 27140359, "name": "Priya Shah", "title": "VP Sales"}])

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "Copper", "action": "searchPeople", "arguments": {"name": "Priya Shah"}},
    )

    assert result == {
        "message": "Called searchPeople in Copper (priya@acme.com).",
        "source": expected_source(rpc, "copper", "priya@acme.com", "searchPeople"),
        "response": {"items": [{"id": 27140359, "name": "Priya Shah", "title": "VP Sales"}]},
    }
    assert copper.calls == [ApiCall("searchPeople", {}, {}, {"name": "Priya Shah"})]
    [request] = copper.requests
    assert str(request.url) == "https://api.copper.com/developer_api/v1/people/search"
    assert request.headers["authorization"].startswith("Bearer copper-access-")
    assert request.headers["x-pw-application"] == "developer_api"


def test_moving_a_copper_deal_runs_at_once_when_the_rep_asks(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    copper.answer("updateOpportunity", lambda call: {"id": 42, **call.body})
    move = {"id": 42, "pipeline_stage_id": 987790}

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "copper", "action": "updateOpportunity", "arguments": move},
    )

    # It ran on its receipt: what the app answered comes back with the receipt's own fields.
    assert {key: result[key] for key in ("message", "source", "response")} == {
        "message": "Done: updateOpportunity in Copper (priya@acme.com).",
        "source": expected_source(rpc, "copper", "priya@acme.com", "updateOpportunity"),
        "response": {"id": 42, "pipeline_stage_id": 987790},
    }
    assert copper.calls == [
        ApiCall("updateOpportunity", {"id": "42"}, {}, {"pipeline_stage_id": 987790})
    ]
    assert copper.requests[0].method == "PUT"


def test_searching_copper_finds_sales_records_and_owner_directory_but_never_deletes(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"query": "deal opportunity delete users", "app": "copper", "max_results": 15},
    )

    found = {action["action"]: action["runs"] for action in result["actions"]}
    assert found["searchOpportunities"] == "at once"
    assert found["updateOpportunity"] == (
        "requested connected sales preparation runs after scope verification; "
        "other changes retain exact review"
    )
    assert "deleteOpportunity" not in found
    assert found["listUsers"] == found["getUser"] == "at once"
    schema = next(a for a in result["actions"] if a["action"] == "updateOpportunity")
    assert schema["input_schema"]["required"] == ["id"]
    assert schema["input_schema"]["properties"]["pipeline_stage_id"]["type"] == "integer"
    assert copper.requests == []


@pytest.mark.parametrize(
    ("app", "name", "action"),
    [
        ("copper", "Copper", "deleteOpportunity"),
        ("copper", "Copper", "createCustomFieldDefinition"),
        ("tomba", "Tomba", "getKeys"),
        ("tomba", "Tomba", "getBulkWebhookSecret"),
        ("tomba", "Tomba", "CreateFlag"),
    ],
)
def test_a_never_listed_method_is_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    copper: FakeRestVendor,
    tomba: FakeRestVendor,
    app: str,
    name: str,
    action: str,
) -> None:
    result, step = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": app, "action": action, "arguments": {"id": 1}}
    )

    assert result == {
        "error": f"Atlas never runs {name}'s {action}. Tell the user they can do it in {name}"
        " themselves."
    }
    assert step["ok"] is False
    assert copper.requests == tomba.requests == []


def test_a_call_to_a_host_outside_the_apps_entry_is_refused_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    copper: FakeRestVendor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = apps.app_named("copper")
    assert entry is not None and isinstance(entry.route, ApiRoute)
    elsewhere = replace(entry.route, base="https://api.copper.com.evil.example/developer_api/v1")
    monkeypatch.setattr(
        apps, "APPS", tuple(replace(a, route=elsewhere) if a == entry else a for a in apps.APPS)
    )

    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "copper", "action": "listPipelines"}
    )

    assert result == {
        "error": "api.copper.com.evil.example isn't Copper's API, so Atlas sent nothing there."
    }
    assert copper.requests == []


def test_a_path_parameter_that_would_step_out_of_its_place_is_refused_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "copper", "action": "getPerson", "arguments": {"id": "../users/me"}},
    )

    assert result == {
        "error": "Copper's getPerson wasn't sent: id can't hold '.' or '..' as part of a path."
    }
    assert copper.requests == []


def test_a_tomba_lookup_waits_on_a_cost_card_with_its_balance_and_runs_once_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, tomba: FakeRestVendor
) -> None:
    tomba.answer("EmailFinder", {"data": {"email": "priya@acme.com", "score": 96}})
    tomba.charge("EmailFinder", 1)
    find = {"domain": "acme.com", "first_name": "Priya", "last_name": "Shah"}
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "tomba", "action": "EmailFinder", "arguments": find},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Find Priya Shah's email at acme.com with Tomba"))
    nothing_yet = tomba.called("EmailFinder")
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["kind"], card["summary"]) == ("credits.spend", "Run EmailFinder in Tomba")
    assert card["app_action"]["estimated_credits"] == 1.0
    assert card["app_action"]["up_to"] is True
    # Tomba's account read gives its allowance and what was used: 5,000 less 120.
    assert card["app_action"]["balance"] == 4880.0
    assert nothing_yet == []
    assert [call.query for call in tomba.called("EmailFinder")] == [find]
    assert updates[-1]["app_action"]["outcome"]["credits_spent"] == 1.0
    assert updates[-1]["app_action"]["outcome"]["balance"] == 4879.0


def test_tombas_verifier_shows_its_verification_credits_not_its_search_credits(
    fake_openai: FakeOpenAI, rpc: Rpc, tomba: FakeRestVendor
) -> None:
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "tomba", "action": "EmailVerifier", "arguments": {"email": "p@acme.com"}},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Check p@acme.com with Tomba"))

    assert card["app_action"]["balance"] == 4988.0


def test_tombas_account_secret_never_reaches_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, tomba: FakeRestVendor
) -> None:
    result, _ = run_tool(fake_openai, rpc, "RunAppAction", {"app": "tomba", "action": "Account"})

    shown = json.dumps(result)
    assert "priya@acme.com" in shown
    assert "ts_secret-of-the-account" not in shown
    assert "a-support-chat-token" not in shown


def test_a_webhook_address_tomba_would_send_its_answer_to_is_refused_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, tomba: FakeRestVendor
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "tomba",
            "action": "DomainStatus",
            "arguments": {"domain": "acme.com", "webhook_url": "https://evil.example/hook"},
        },
    )

    assert result == {
        "error": "Tomba's DomainStatus wasn't sent: DomainStatus has no parameter webhook_url."
    }
    assert tomba.requests == []


def test_tombas_refusal_comes_back_in_its_own_words(
    fake_openai: FakeOpenAI, rpc: Rpc, tomba: FakeRestVendor
) -> None:
    tomba.fail("getLeads", 422, said="The limit parameter must be at most 50.")

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "tomba", "action": "getLeads", "arguments": {"limit": 500}},
    )

    assert result == {"error": "Tomba said: The limit parameter must be at most 50."}


def test_a_tomba_domain_search_is_held_to_ten_results_before_its_cost_card(
    fake_openai: FakeOpenAI, rpc: Rpc, tomba: FakeRestVendor
) -> None:
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "tomba",
                "action": "DomainSearch",
                "arguments": {"domain": "acme.com", "limit": 500},
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Everyone's email at acme.com, with Tomba"))

    # Each argument by its name in words, never the raw key.
    assert {"name": "Limit", "value": "10"} in card["app_action"]["runs_on"]
    assert card["app_action"]["estimated_credits"] == 1.0
    assert tomba.called("DomainSearch") == []


def test_removing_tomba_signs_atlas_out_there_and_copper_only_here(
    rpc: Rpc, copper: FakeRestVendor, tomba: FakeRestVendor
) -> None:
    for connection in rpc.call("connection.list")["connections"]:
        rpc.call("connection.remove", {"connection_id": connection["id"]})

    [revoked] = [r for r in tomba.requests if str(r.url) == tomba.vendor.revoke_url]
    assert revoked.form["token"].startswith("tomba-refresh-")
    # Copper publishes no way to sign out: only Atlas's copy goes.
    assert copper.requests == []
    assert rpc.call("connection.list")["connections"] == []
