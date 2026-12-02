"""Shared discovery reaches native sales accounts and newly exposed effects require exact review."""

from fastapi.testclient import TestClient

from tests.api.action_decisions import commit, result
from tests.api.apollo_chat import connect_apollo, run_tool
from tests.api.instantly_chat import connect_instantly
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of
from tests.api.tool_runs import tool_output
from tests.fakes.fake_apollo import ApolloUser, FakeApollo
from tests.fakes.fake_clay import FakeClay
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def connected(rpc: Rpc, vendor: FakeInstantly) -> None:
    vendor.add_workspace("ws-acme", "Acme Outbound", key="inst-key-acme-0123456789")
    connect_instantly(rpc, vendor)


def test_tool_discovery_routes_native_sales_to_the_shared_guide(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    described, _ = run_tool(
        fake_openai, rpc, "GetDynamicTools", {"namespace": "apps", "toolName": "SearchAppActions"}
    )
    assert described["usage_guide"] == "using-sales-apis"
    assert "HubSpot" in described["description"]


def test_shared_search_finds_previously_unavailable_instantly_actions(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    connected(rpc, fake_instantly)
    found, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"app": "Instantly", "query": "create custom tag", "max_results": 15},
    )
    operation = next(a for a in found["actions"] if a["action"] == "createCustomTag")
    assert "exact action review" in operation["runs"]
    assert operation["input_schema"]["properties"]["body"]["required"] == ["label"]
    assert found["usage_guides"]["instantly"] == "using-instantly"


def test_new_instantly_write_waits_and_only_approved_exact_request_dispatches(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    connected(rpc, fake_instantly)
    fake_instantly.answer("POST", "/api/v2/custom-tags", {"id": "tag-1", "label": "Acme"})
    arguments = {
        "app": "instantly",
        "action": "createCustomTag",
        "arguments": {"body": {"label": "Acme"}},
    }
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="new-tag"))
    fake_openai.reply("Ready for review.")
    events = rpc.submit(
        rpc.call("session.create")["session_id"],
        "Create a custom tag called Acme in my Instantly account",
    )
    assert not fake_instantly.requests
    assert tool_output(fake_openai, "new-tag")["approval_id"] == card_of(events)["id"]
    done = result(commit(fake_openai, rpc, events))
    assert "error" not in done
    [sent] = fake_instantly.requests
    assert (sent.method, sent.path, sent.body) == ("POST", "/api/v2/custom-tags", {"label": "Acme"})


def test_native_read_reuses_selected_connection_and_returns_evidence(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    connected(rpc, fake_instantly)
    fake_instantly.answer("GET", "/api/v2/accounts", {"items": [{"email": "rep@acme.com"}]})
    read, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "instantly", "action": "listAccount"}
    )
    assert read["response"]["items"] == [{"email": "rep@acme.com"}]
    assert read["source"]["provider"] == "instantly"
    assert read["source"]["connection_id"]


def test_apollo_lists_the_connected_servers_tools_beyond_the_convenience_allowlist(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_apollo: FakeApollo,
) -> None:
    connect_apollo(
        rpc,
        browser,
        fake_apollo,
        ApolloUser("u-priya", "priya@acme.com", name="Priya", team_id="t-acme"),
    )
    fake_apollo.requests.clear()
    found, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"app": "Apollo", "query": "apollo emailer messages send now", "max_results": 15},
    )
    action = next(a for a in found["actions"] if a["action"] == "apollo_emailer_messages_send_now")
    assert "exact action review" in action["runs"]
    assert not fake_apollo.tool_calls
    assert any(request.body.get("method") == "tools/list" for request in fake_apollo.requests)


def test_clay_direct_api_read_uses_the_connected_key(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_clay: FakeClay,
) -> None:
    from tests.api.test_ws_prospect_research import connect_clay

    connect_clay(rpc, fake_clay, balance=321)
    fake_clay.requests.clear()
    read, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "Clay", "action": "getCreditBalance"}
    )
    assert read["source"]["provider"] == "clay"
    assert "response" in read
    assert [(r.method, r.path) for r in fake_clay.requests] == [("GET", "/credits/balance")]
