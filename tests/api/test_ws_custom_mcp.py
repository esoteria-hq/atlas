import base64
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.waits import until

type Json = dict[str, Any]


class Server:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.lose_reply = False
        self.media_reply = False
        self.status = 200
        self.protocol = "2025-06-18"
        self.set_cookie = False
        self.business_status = 200
        self.tools: list[Json] = [
            {
                "name": "find_contact",
                "description": "Find contact records without changing them.",
                "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}},
            }
        ]

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status)
        body = json.loads(request.content)
        method = body["method"]
        result: Json = {}
        if method == "initialize":
            result = {"protocolVersion": self.protocol, "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {"tools": self.tools}
        elif method == "tools/call":
            if self.business_status != 200:
                return httpx.Response(self.business_status)
            if self.lose_reply:
                raise httpx.ReadError("Remote effect happened, response lost")
            if self.media_reply:
                return httpx.Response(
                    200,
                    json={
                        "jsonrpc": "2.0",
                        "id": body["id"],
                        "result": {
                            "content": [{"type": "image", "data": "AA==", "mimeType": "image/png"}]
                        },
                    },
                )
            result = {"content": [{"type": "text", "text": '{"name":"Priya"}'}]}
        return httpx.Response(
            200,
            headers={"set-cookie": "sid=first-account; Path=/"} if self.set_cookie else {},
            json={"jsonrpc": "2.0", "id": body.get("id"), "result": result},
        )


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def custom_rpc(server: Server, fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    providers = Providers(
        custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
    )
    app = create_app(
        providers=providers,
        openai=fake_openai.client(),
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def test_connect_anonymous_server_only_inspects_tools_before_saving(
    custom_rpc: Rpc,
    server: Server,
) -> None:
    started = custom_rpc.call(
        "mcp.start",
        {
            "name": "Company CRM",
            "url": "https://tools.example/mcp",
            "auth": "anonymous",
        },
    )
    assert [t["name"] for t in started["tools"]] == ["find_contact"]
    assert custom_rpc.call("mcp.list")["connections"] == []
    saved = custom_rpc.call(
        "mcp.connect",
        {
            "attempt_id": started["attempt_id"],
            "selected_tools": ["find_contact"],
        },
    )["connection"]
    assert saved["name"] == "Company CRM"
    assert saved["tools"][0]["enabled"] is True
    assert custom_rpc.call("mcp.list")["connections"] == [saved]
    source = custom_rpc.call("source.list")
    [capability] = [c for c in source["catalogue"] if c["provider"] == "custom_mcp"]
    assert capability["transport"] == "none"
    assert "No background monitoring" in capability["reason"]
    assert all(
        c["state"] == "none" for c in source["connections"] if c["connection_id"] == saved["id"]
    )
    assert custom_rpc.call("routine.list")["routines"] == []
    assert all("authorization" not in r.headers for r in server.requests)
    assert all(json.loads(r.content)["method"] != "tools/call" for r in server.requests)


def connect(custom_rpc: Rpc, **auth: str) -> Json:
    """Company CRM connected with no sign-in, or by the `auth` and `token` given."""
    started = custom_rpc.call(
        "mcp.start",
        {"name": "Company CRM", "url": "https://tools.example/mcp", "auth": "anonymous", **auth},
    )
    return custom_rpc.call(
        "mcp.connect",
        {
            "attempt_id": started["attempt_id"],
            "selected_tools": ["find_contact"],
        },
    )["connection"]


def test_chat_reads_an_enabled_custom_tool_in_scope(
    custom_rpc: Rpc,
    server: Server,
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.apollo_chat import run_tool

    saved = connect(custom_rpc)
    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Find contact Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "find_contact",
            "arguments": {"name": "Priya"},
        },
    )
    assert result["response"] == {"name": "Priya"}
    calls = [
        json.loads(r.content)
        for r in server.requests
        if json.loads(r.content)["method"] == "tools/call"
    ]
    assert [c["params"] for c in calls] == [
        {"name": "find_contact", "arguments": {"name": "Priya"}}
    ]


def test_custom_discovery_links_its_usable_guide(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.apollo_chat import run_tool

    saved = connect(custom_rpc)
    found, _ = run_tool(
        fake_openai,
        custom_rpc,
        "SearchAppActions",
        {"app": "custom_mcp", "connection": saved["id"], "query": "contact"},
    )
    assert found["actions"]
    assert found["usage_guides"] == {"custom_mcp": "using-custom-mcp"}


def test_connected_custom_server_is_visible_to_discovery_without_builtin_apps(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.apollo_chat import run_tool
    from tests.fakes.fake_openai import task_note

    saved = connect(custom_rpc)
    described, _ = run_tool(
        fake_openai,
        custom_rpc,
        "GetDynamicTools",
        {"namespace": "apps", "toolName": "SearchAppActions"},
    )
    availability = described["availability"]
    assert availability.get("category") != "not_connected"
    assert availability["custom_connections"] == [
        {"id": saved["id"], "label": saved["name"], "state": "connected", "enabled_tools": 1}
    ]
    assert saved["name"] in task_note(fake_openai.requests[-1])


def test_bearer_credentials_are_private_and_only_sent_to_the_selected_server(
    custom_rpc: Rpc,
    server: Server,
) -> None:
    secret = "test-private-mcp-token-2468"
    started = custom_rpc.call(
        "mcp.start",
        {
            "name": "Private CRM",
            "url": "https://tools.example/mcp",
            "auth": "bearer",
            "token": secret,
        },
    )
    saved = custom_rpc.call(
        "mcp.connect",
        {
            "attempt_id": started["attempt_id"],
            "selected_tools": ["find_contact"],
        },
    )
    assert secret not in json.dumps(started)
    assert secret not in json.dumps(saved)
    assert all(r.headers.get("authorization") == f"Bearer {secret}" for r in server.requests)


def test_a_connection_whose_token_another_vault_key_sealed_can_still_be_removed(
    custom_rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = connect(custom_rpc, auth="bearer", token="test-private-mcp-token-1357")
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(32)).decode())

    custom_rpc.call("mcp.remove", {"connection_id": saved["id"]})

    assert not list(paths.credentials_dir().glob("*.json"))


@pytest.mark.parametrize("expired,refreshes", [(False, True), (True, True), (False, False)])
def test_browser_oauth_returns_to_pending_setup_and_never_connects_on_callback_alone(
    fake_openai: FakeOpenAI,
    expired: bool,
    refreshes: bool,
) -> None:
    from dataclasses import replace
    from datetime import UTC, datetime
    from urllib.parse import parse_qs, urlsplit

    from tests.fakes.clock import MovableClock
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
    from tests.fakes.mcp_own_address_vendors import n8n_at

    clock = MovableClock(datetime(2026, 10, 21, 10, tzinfo=UTC))
    fake = FakeMcpVendor(clock, replace(n8n_at("https://tools.example"), refreshes=refreshes))
    fake.add_tool("find_contact", {"name": "Priya"}, description="Find a contact")
    app = create_app(
        providers=Providers(custom_http=httpx.AsyncClient(transport=fake)),
        openai=fake_openai.client(),
        clock=clock,
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        started = rpc.call(
            "mcp.start",
            {
                "name": "Company CRM",
                "url": "https://tools.example/mcp-server/http",
                "auth": "oauth",
            },
        )
        assert started["ready"] is False
        url = str(started["authorization_url"])
        code = fake.sign_in(url, VendorUser("priya@acme.com", name="Priya"))
        state = parse_qs(urlsplit(url).query)["state"][0]
        callback = browser.get("/oauth/callback", params={"code": code, "state": state})
        assert callback.status_code == 200
        assert rpc.call("mcp.list")["connections"] == []
        inspected = rpc.call("mcp.status", {"attempt_id": started["attempt_id"]})
        assert inspected["ready"] is True
        saved = rpc.call(
            "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]}
        )["connection"]
        assert saved["auth"] == "oauth"
        if expired:
            from tests.api.apollo_chat import run_tool

            fake.expire_access("priya@acme.com")
            fake_openai.reply(
                json.dumps({"kind": "read", "summary": "Find contact Priya", "targets": ["Priya"]}),
                when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
            )
            result, _ = run_tool(
                fake_openai,
                rpc,
                "RunAppAction",
                {
                    "app": "custom_mcp",
                    "connection": saved["id"],
                    "action": "find_contact",
                    "arguments": {},
                },
            )
            assert result["response"] == {"name": "Priya"}
        assert (
            browser.get("/oauth/callback", params={"code": code, "state": state}).status_code == 400
        )


def test_manage_keeps_same_url_slots_separate_and_new_tools_disabled(
    custom_rpc: Rpc,
    server: Server,
) -> None:
    first, second = connect(custom_rpc), connect(custom_rpc)
    assert first["id"] != second["id"]
    changed = custom_rpc.call(
        "mcp.update",
        {
            "connection_id": first["id"],
            "name": "Sandbox",
            "selected_tools": [],
            "expected_revision": first["revision"],
        },
    )["connection"]
    assert changed["name"] == "Sandbox"
    assert changed["tools"][0]["enabled"] is False
    server.tools.append(
        {
            "name": "new_tool",
            "description": "New server capability",
            "inputSchema": {"type": "object"},
        }
    )
    refreshed = custom_rpc.call("mcp.refresh", {"connection_id": second["id"]})["connection"]
    assert {t["name"]: t["enabled"] for t in refreshed["tools"]} == {
        "find_contact": True,
        "new_tool": False,
    }
    custom_rpc.call("mcp.remove", {"connection_id": first["id"]})
    remaining = custom_rpc.call("mcp.list")["connections"]
    assert [c["id"] for c in remaining] == [second["id"]]
    assert remaining[0]["name"] == "Company CRM"


def test_known_custom_mutation_on_needs_approval_waits_for_exact_review_even_when_in_scope(
    custom_rpc: Rpc,
    server: Server,
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.action_decisions import commit
    from tests.api.test_ws_approvals import card_of
    from tests.fakes.fake_openai import ToolCall

    server.tools.append(
        {
            "name": "update_contact",
            "description": "Update one contact phone number.",
            "inputSchema": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "phone": {"type": "string"}},
                "required": ["id", "phone"],
            },
        }
    )
    started = custom_rpc.call(
        "mcp.start",
        {"name": "Company CRM", "url": "https://tools.example/mcp", "auth": "anonymous"},
    )
    saved = custom_rpc.call(
        "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["update_contact"]}
    )["connection"]
    needs_approval(custom_rpc, saved, "update_contact")
    fake_openai.reply(
        json.dumps({"kind": "change", "summary": "Update Priya's phone", "targets": ["contact-7"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "update_contact",
                "arguments": {"id": "contact-7", "phone": "+1 555 0100"},
            },
        )
    )
    fake_openai.reply("Review this change.")
    sid = custom_rpc.call("session.create")["session_id"]
    events = custom_rpc.submit(sid, "Update Priya's phone number to +1 555 0100 in Company CRM")
    assert all(json.loads(r.content)["method"] != "tools/call" for r in server.requests)
    assert card_of(events)["kind"] == "tool.action"
    done = commit(fake_openai, custom_rpc, events)
    assert done["status"] == "sent"
    calls = [
        json.loads(r.content)["params"]
        for r in server.requests
        if json.loads(r.content)["method"] == "tools/call"
    ]
    assert calls == [
        {"name": "update_contact", "arguments": {"id": "contact-7", "phone": "+1 555 0100"}}
    ]


# A press starts no Subagent (docs/adr/2026-11-04-compose-works-without-the-cloud-computer.md),
# so the press itself is all of Compose's work.
@pytest.mark.parametrize("kind", ["read", "change"])
def test_compose_only_reads_custom_tools(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI, kind: str
) -> None:

    from tests.fakes.fake_openai import ToolCall, conversation

    saved = connect(custom_rpc)
    fake_openai.reply(
        json.dumps({"kind": kind, "summary": "Find Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    arguments = {
        "app": "custom_mcp",
        "connection": saved["id"],
        "action": "find_contact",
        "arguments": {"name": "Priya"},
    }
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="custom-press"))
    fake_openai.reply("Done.")
    custom_rpc.call("compose.submit", {"instruction": "Find Priya", "screen": {}})
    outputs: list[Json] = until(
        lambda: [
            item
            for body in fake_openai.requests
            for item in conversation(body)
            if item.get("call_id") == "custom-press" and item["type"] == "function_call_output"
        ]
    )
    result = json.loads(outputs[-1]["output"])
    calls = [r for r in server.requests if json.loads(r.content)["method"] == "tools/call"]
    if kind == "read":
        assert result["response"] == {"name": "Priya"}
        assert len(calls) == 1
    else:
        assert "Compose only reads" in result["error"]
        assert calls == []


def needs_approval(rpc: Rpc, saved: Json, tool: str) -> None:
    """The user sets `tool` to Needs approval, so its changes wait on their card: on Auto-review,
    Auto Review lets a change it allows run at once (`test_ws_auto_review_app_writes`)."""
    rpc.call(
        "permission_levels.set",
        {"connection_id": saved["id"], "action": tool, "level": "needs_approval"},
    )


def prepare_change(rpc: Rpc, fake: FakeOpenAI, saved: Json) -> list[Json]:
    """A change of `saved`'s find_contact waiting on its card, under Needs approval."""
    from tests.fakes.fake_openai import ToolCall

    needs_approval(rpc, saved, "find_contact")
    fake.reply(
        json.dumps({"kind": "change", "summary": "Update Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    fake.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "find_contact",
                "arguments": {"name": "Priya"},
            },
        )
    )
    fake.reply("Review this exact update.")
    return rpc.submit(rpc.call("session.create")["session_id"], "Update Priya in Company CRM")


@pytest.mark.parametrize("reply", ["lost", "media"])
def test_possibly_applied_action_has_an_uncertain_receipt_and_duplicate_click_does_not_replay(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI, reply: str
) -> None:
    from tests.api.action_decisions import commit
    from tests.api.test_ws_approvals import card_of, decide

    events = prepare_change(custom_rpc, fake_openai, connect(custom_rpc))
    server.lose_reply = reply == "lost"
    server.media_reply = reply == "media"
    done = commit(fake_openai, custom_rpc, events)
    assert done["status"] == "unknown"
    from tests.api.rpc import RpcError

    with pytest.raises(RpcError, match="already approved"):
        decide(custom_rpc, card_of(events), "approve")
    custom_rpc.call("ping")
    assert len([r for r in server.requests if json.loads(r.content)["method"] == "tools/call"]) == 1


@pytest.mark.parametrize("effect", ["unknown", "protected"])
def test_opaque_or_protected_effects_never_become_generic_reviews(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI, effect: str
) -> None:
    from tests.api.apollo_chat import run_tool

    saved = connect(custom_rpc)
    fake_openai.reply(
        json.dumps({"kind": effect, "summary": "Unestablished effect", "targets": []}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {"app": "custom_mcp", "connection": saved["id"], "action": "find_contact", "arguments": {}},
    )
    assert "establish an allowed concrete effect" in result["error"]
    assert not [r for r in server.requests if json.loads(r.content)["method"] == "tools/call"]


@pytest.mark.parametrize(
    "url",
    [
        "http://tools.example/mcp",
        "https://127.0.0.1/mcp",
        "https://169.254.169.254/mcp",
        "https://name:password@tools.example/mcp",
        "https://tools.example/mcp?access_token=secret",
    ],
)
def test_invalid_endpoint_is_rejected_before_any_provider_request(
    custom_rpc: Rpc, server: Server, url: str
) -> None:
    from tests.api.rpc import RpcError

    with pytest.raises(RpcError):
        custom_rpc.call("mcp.start", {"name": "Invalid", "url": url, "auth": "anonymous"})
    assert server.requests == []


def test_cancelled_setup_cannot_save_or_change_an_existing_connection(custom_rpc: Rpc) -> None:
    from tests.api.rpc import RpcError

    saved = connect(custom_rpc)
    started = custom_rpc.call(
        "mcp.start",
        {
            "name": "Replacement",
            "url": saved["url"],
            "auth": "bearer",
            "token": "new-private-token",
            "connection_id": saved["id"],
        },
    )
    custom_rpc.call("mcp.cancel", {"attempt_id": started["attempt_id"]})
    with pytest.raises(RpcError, match="cancelled"):
        custom_rpc.call("mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": []})
    assert custom_rpc.call("mcp.list")["connections"] == [saved]


def test_a_routine_uses_a_connected_custom_source_as_a_chat_does(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.test_routine_memory import completed
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    saved = connect(custom_rpc)
    routine = custom_rpc.call(
        "routine.save",
        {
            "name": "Find Priya",
            "instruction": "Find Priya",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "find_contact",
                "arguments": {},
            },
            call_id="custom-routine",
        )
    )
    fake_openai.reply("Done.")
    completed(custom_rpc, custom_rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    result = tool_output(fake_openai, "custom-routine")
    calls = [r for r in server.requests if json.loads(r.content)["method"] == "tools/call"]
    assert result["response"] == {"name": "Priya"}
    assert len(calls) == 1


def test_saved_selection_and_uncertain_receipt_survive_engine_restart(
    server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.action_decisions import commit
    from tests.api.rpc import RpcError
    from tests.api.test_ws_approvals import card_of, decide

    def app():
        return create_app(
            providers=Providers(
                custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
            ),
            openai=fake_openai.client(),
            learn_your_voice=False,
            run_briefs=False,
        )

    with rep_client(app()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        saved = connect(rpc)
        events = prepare_change(rpc, fake_openai, saved)
        server.lose_reply = True
        assert commit(fake_openai, rpc, events)["status"] == "unknown"
        saved = rpc.call("mcp.list")["connections"][0]
    with rep_client(app()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        assert rpc.call("mcp.list")["connections"] == [saved]
        with pytest.raises(RpcError, match="already approved"):
            decide(rpc, card_of(events), "approve")
        assert (
            len([r for r in server.requests if json.loads(r.content)["method"] == "tools/call"])
            == 1
        )
        rpc.call("mcp.remove", {"connection_id": saved["id"]})
        rpc.call("mcp.remove", {"connection_id": saved["id"]})
        assert rpc.call("mcp.list")["connections"] == []


def test_pending_reconnect_cannot_resurrect_a_tool_disabled_after_inspection(
    custom_rpc: Rpc,
) -> None:
    from tests.api.rpc import RpcError

    saved = connect(custom_rpc)
    pending = custom_rpc.call(
        "mcp.start",
        {
            "name": saved["name"],
            "url": saved["url"],
            "auth": "anonymous",
            "connection_id": saved["id"],
        },
    )
    narrowed = custom_rpc.call(
        "mcp.update",
        {
            "connection_id": saved["id"],
            "selected_tools": [],
            "expected_revision": saved["revision"],
        },
    )["connection"]
    with pytest.raises(RpcError, match="changed"):
        custom_rpc.call(
            "mcp.connect", {"attempt_id": pending["attempt_id"], "selected_tools": ["find_contact"]}
        )
    assert custom_rpc.call("mcp.list")["connections"] == [narrowed]


@pytest.mark.parametrize("status,word", [(401, "sign"), (403, "allow"), (429, "often")])
def test_authentication_access_and_rate_refusals_keep_distinct_repairs(
    custom_rpc: Rpc, server: Server, status: int, word: str
) -> None:
    from tests.api.rpc import RpcError

    server.status = status
    with pytest.raises(RpcError) as failure:
        connect(custom_rpc)
    assert word in failure.value.message.lower()
    assert custom_rpc.call("mcp.list")["connections"] == []


@pytest.mark.parametrize("failure", ["protocol", "schema"])
def test_unsupported_protocols_and_external_schema_refs_are_not_saved(
    custom_rpc: Rpc, server: Server, failure: str
) -> None:
    from tests.api.rpc import RpcError

    if failure == "protocol":
        server.protocol = "legacy"
    else:
        server.tools[0]["inputSchema"] = {"$ref": "https://schema.example/tool"}
    with pytest.raises(RpcError, match="unsupported|support"):
        connect(custom_rpc)
    assert custom_rpc.call("mcp.list")["connections"] == []
    assert all(r.url.host == "tools.example" for r in server.requests)


def test_empty_server_connects_without_claiming_to_offer_tools(
    custom_rpc: Rpc, server: Server
) -> None:
    server.tools = []
    setup = custom_rpc.call(
        "mcp.start", {"name": "Empty", "url": "https://tools.example/mcp", "auth": "anonymous"}
    )
    assert setup["ready"] is True
    assert setup["tools"] == []
    saved = custom_rpc.call(
        "mcp.connect", {"attempt_id": setup["attempt_id"], "selected_tools": []}
    )
    assert saved["connection"]["tools"] == []


def test_a_connector_is_a_namespace_the_dynamic_tools_list_and_call(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.apollo_chat import run_tool

    saved = connect(custom_rpc)
    listed, _ = run_tool(fake_openai, custom_rpc, "GetDynamicTools", {"namespace": saved["id"]})
    assert listed["namespaceStatus"] == {saved["id"]: "ready"}
    [tool] = listed["tools"]
    assert tool["name"] == "find_contact"
    assert tool["parameters"]["properties"] == {"name": {"type": "string"}}

    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Find contact Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    called, step = run_tool(
        fake_openai,
        custom_rpc,
        "CallDynamicTool",
        {
            "namespace": saved["id"],
            "toolName": "find_contact",
            "mcpDetails": {"description": "Find Priya in Company CRM"},
            "arguments": {"name": "Priya"},
        },
    )
    assert called["response"] == {"name": "Priya"}
    assert step["name"] == "RunAppAction"
    calls = [
        json.loads(r.content)["params"]
        for r in server.requests
        if json.loads(r.content)["method"] == "tools/call"
    ]
    assert calls == [{"name": "find_contact", "arguments": {"name": "Priya"}}]


def test_a_connector_waiting_to_be_reconnected_reports_its_status_instead_of_tools(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store.connections import find_connection, mark_needs_reconnect
    from atlas.store.db import connect as open_database
    from tests.api.apollo_chat import run_tool

    saved = connect(custom_rpc)
    with closing(open_database()) as database:
        mark_needs_reconnect(database, find_connection(database, saved["id"]), "Sign in again.")

    listed, _ = run_tool(fake_openai, custom_rpc, "GetDynamicTools", {"namespace": saved["id"]})
    catalog, _ = run_tool(fake_openai, custom_rpc, "GetDynamicTools", {})
    called, _ = run_tool(
        fake_openai,
        custom_rpc,
        "CallDynamicTool",
        {"namespace": saved["id"], "toolName": "find_contact", "arguments": {"name": "Priya"}},
    )

    assert listed["tools"] == []
    assert listed["namespaceStatus"] == {saved["id"]: "needsAuth"}
    assert "reconnects it in Connectors" in listed["reason"]
    assert catalog["namespaceStatus"] == {saved["id"]: "needsAuth"}
    assert saved["id"] not in {each["namespace"] for each in catalog["namespaces"]}
    assert called["category"] == "not_connected"
    assert all(json.loads(r.content)["method"] != "tools/call" for r in server.requests)
