"""Review regressions through real profile RPC and scripted hosted MCP/OAuth transports."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.action_decisions import commit
from tests.api.apollo_chat import run_tool
from tests.api.finance_chat import switch_finance
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_custom_mcp import Json, Server, connect, prepare_change
from tests.api.test_ws_custom_mcp import custom_rpc as custom_rpc
from tests.api.test_ws_custom_mcp import server as server
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.fakes.mcp_own_address_vendors import n8n_at


def application(http: httpx.AsyncClient, fake: FakeOpenAI) -> FastAPI:
    return create_app(
        providers=Providers(custom_http=http),
        openai=fake.client(),
        learn_your_voice=False,
        run_briefs=False,
    )


@pytest.mark.parametrize(
    "result", [None, {}, {"content": [{"type": "text"}]}, {"content": [], "structuredContent": []}]
)
def test_malformed_mutation_reply_is_uncertain_and_never_replayed(
    fake_openai: FakeOpenAI, result: object
) -> None:
    server = Server()

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["method"] == "tools/call":
            server.requests.append(request)
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})
        return server.answer(request)

    app = application(httpx.AsyncClient(transport=httpx.MockTransport(respond)), fake_openai)
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        events = prepare_change(rpc, fake_openai, connect(rpc))
        assert commit(fake_openai, rpc, events)["status"] == "unknown"
        from tests.api.test_ws_approvals import card_of, decide

        with pytest.raises(RpcError, match="already approved"):
            decide(rpc, card_of(events), "approve")
        assert (
            len([r for r in server.requests if json.loads(r.content)["method"] == "tools/call"])
            == 1
        )


@pytest.mark.parametrize("url", ["https://mcp.ramp.com/mcp", "https://mcp.ramp.com./mcp"])
def test_disabled_finance_server_cannot_be_enrolled_as_custom(
    fake_openai: FakeOpenAI, url: str
) -> None:
    server = Server()
    app = application(httpx.AsyncClient(transport=httpx.MockTransport(server.answer)), fake_openai)
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        with pytest.raises(RpcError, match="switched off"):
            Rpc(socket).call("mcp.start", {"name": "Ramp", "url": url, "auth": "anonymous"})
        assert server.requests == []


def test_disabling_finance_fences_an_already_connected_custom_slot(fake_openai: FakeOpenAI) -> None:
    server = Server()
    app = application(httpx.AsyncClient(transport=httpx.MockTransport(server.answer)), fake_openai)
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        switch_finance(ramp=True)
        setup = rpc.call(
            "mcp.start", {"name": "Ramp", "url": "https://mcp.ramp.com/mcp", "auth": "anonymous"}
        )
        saved = rpc.call(
            "mcp.connect", {"attempt_id": setup["attempt_id"], "selected_tools": ["find_contact"]}
        )["connection"]
        events = prepare_change(rpc, fake_openai, saved)
        server.requests.clear()
        switch_finance(ramp=False)
        assert commit(fake_openai, rpc, events)["status"] == "failed"
        assert server.requests == []


@pytest.mark.parametrize("refreshes", [False, True])
def test_oauth_business_refusal_repairs_later_calls_without_replaying(
    fake_openai: FakeOpenAI, refreshes: bool
) -> None:
    clock = MovableClock(datetime(2026, 10, 21, 10, tzinfo=UTC))
    oauth = FakeMcpVendor(clock, replace(n8n_at("https://tools.example"), refreshes=refreshes))
    server = Server()
    business: list[httpx.Request] = []
    refuse = True

    async def respond(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/mcp-server/http":
            body = json.loads(request.content)
            if body["method"] == "tools/call":
                business.append(request)
                if refuse:
                    return httpx.Response(401)
            return server.answer(request)
        return await oauth.handle_async_request(request)

    app = create_app(
        providers=Providers(custom_http=httpx.AsyncClient(transport=httpx.MockTransport(respond))),
        openai=fake_openai.client(),
        clock=clock,
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        started = rpc.call(
            "mcp.start",
            {"name": "CRM", "url": "https://tools.example/mcp-server/http", "auth": "oauth"},
        )
        url = str(started["authorization_url"])
        code = oauth.sign_in(url, VendorUser("priya@acme.com", name="Priya"))
        state = parse_qs(urlsplit(url).query)["state"][0]
        assert (
            browser.get("/oauth/callback", params={"code": code, "state": state}).status_code == 200
        )
        saved = rpc.call(
            "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]}
        )["connection"]
        fake_openai.reply(
            json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
            when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
        )
        args: Json = {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "find_contact",
            "arguments": {},
        }
        result, _ = run_tool(fake_openai, rpc, "RunAppAction", args)
        assert "error" in result
        assert len(business) == 1
        [current] = rpc.call("mcp.list")["connections"]
        assert current["state"] == ("connected" if refreshes else "needs_reconnect")
        assert len(oauth.refreshes) == int(refreshes)
        if refreshes:
            refuse = False
            fake_openai.reply(
                json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
                when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
            )
            result, _ = run_tool(fake_openai, rpc, "RunAppAction", args)
            assert result["response"] == {"name": "Priya"}
            assert len(business) == 2
            assert business[0].headers["authorization"] != business[1].headers["authorization"]


def reconnect(rpc: Rpc, saved: Json) -> None:
    """The user's Reconnect on Connectors for `saved`, choosing find_contact again."""
    started = rpc.call(
        "mcp.start",
        {
            "name": saved["name"],
            "url": saved["url"],
            "auth": "anonymous",
            "connection_id": saved["id"],
        },
    )
    rpc.call(
        "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]}
    )


@pytest.mark.parametrize("change", ["schema", "reconnected_schema", "remove"])
def test_changed_access_invalidates_an_already_prepared_custom_review(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI, change: str
) -> None:
    saved = connect(custom_rpc)
    events = prepare_change(custom_rpc, fake_openai, saved)
    if change == "schema":
        server.tools[0]["description"] = "A materially changed remote operation"
    elif change == "reconnected_schema":
        server.tools[0]["inputSchema"] = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "delete": {"type": "boolean"}},
        }
        reconnect(custom_rpc, saved)
    else:
        custom_rpc.call("mcp.remove", {"connection_id": saved["id"]})
    done = commit(fake_openai, custom_rpc, events)
    assert done["status"] == "failed"
    assert not [r for r in server.requests if json.loads(r.content)["method"] == "tools/call"]
    if change == "reconnected_schema":
        assert done["problem"] == (
            "This action changed in Company CRM after its card was made, so it didn't run. "
            "Ask Atlas for it again to see a new card."
        )


# The card reviews the tool and its arguments, not the sign-in: a Reconnect makes a new sign-in,
# and a yes the user gives on the card after it is a yes to the same tool, so it runs. A sign-in
# that changes while the call runs is still fenced (`custom_mcp._guard`, `live.token`).
def test_a_yes_after_a_reconnect_that_keeps_the_tool_runs_it_once(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect(custom_rpc)
    events = prepare_change(custom_rpc, fake_openai, saved)
    reconnect(custom_rpc, saved)

    done = commit(fake_openai, custom_rpc, events)

    assert done["status"] == "sent"
    calls = [
        json.loads(r.content)["params"]
        for r in server.requests
        if json.loads(r.content)["method"] == "tools/call"
    ]
    assert calls == [{"name": "find_contact", "arguments": {"name": "Priya"}}]
