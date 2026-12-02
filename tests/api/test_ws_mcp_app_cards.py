"""MCP App cards (GLOSSARY: MCP App card), through real profile RPC and a scripted MCP server: a
chat's MCP step whose tool names a `ui://` app shows that app under the reply, and the app's own
tool calls run only after a click, only reads of its connection
(docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md)."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import httpx
import pytest

from atlas import paths
from atlas.api.app import create_app
from atlas.api.mcp_app_cards import MOST_CALLS
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_custom_mcp import Json, Server
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

APP = "ui://crm/contact"
PAGE = "<!doctype html><html><body><div id='contact'></div></body></html>"


class AppServer(Server):
    """The CRM server, its find_contact showing its answers in an MCP App."""

    def __init__(self) -> None:
        super().__init__()
        self.tools[0]["_meta"] = {"ui": {"resourceUri": APP}}
        self.tools.append(
            {
                "name": "update_contact",
                "description": "Change a contact record.",
                "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}},
            }
        )

    def answer(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["method"] != "resources/read":
            return super().answer(request)
        self.requests.append(request)
        content: Json = {
            "uri": body["params"]["uri"],
            "mimeType": "text/html;profile=mcp-app",
            "text": PAGE,
            "_meta": {
                "ui": {
                    "csp": {
                        "connectDomains": ["https://api.crm.example", "http://plain.example"],
                        "resourceDomains": ["https://cdn.crm.example/", "javascript:alert(1)"],
                    }
                }
            },
        }
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"contents": [content]}}
        )


@pytest.fixture
def app_rpc(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, AppServer]]:
    server = AppServer()
    providers = Providers(
        custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
    )
    app = create_app(
        providers=providers, openai=fake_openai.client(), learn_your_voice=False, run_briefs=False
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket), server


def _connect(rpc: Rpc) -> Json:
    started = rpc.call(
        "mcp.start",
        {"name": "Company CRM", "url": "https://tools.example/mcp", "auth": "anonymous"},
    )
    return rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact", "update_contact"]},
    )["connection"]


def _effect(fake: FakeOpenAI, kind: str) -> None:
    fake.reply(
        json.dumps({"kind": kind, "summary": "Contact Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )


def _find_priya(rpc: Rpc, fake: FakeOpenAI, saved: Json) -> tuple[str, list[Json]]:
    """A chat whose run reads Priya with find_contact: its session and its events."""
    rpc.settle_review_turns()
    _effect(fake, "read")
    fake.reply(
        ToolCall(
            "apps_api_call",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "find_contact",
                "arguments": {"name": "Priya"},
            },
            call_id="call-1",
        )
    )
    fake.reply("Here's Priya.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Find Priya in our CRM")


def test_an_mcp_step_whose_tool_has_an_app_shows_it_under_the_reply(
    app_rpc: tuple[Rpc, AppServer], fake_openai: FakeOpenAI
) -> None:
    rpc, _ = app_rpc
    session_id, events = _find_priya(rpc, fake_openai, _connect(rpc))

    [shown] = [e["payload"] for e in events if e["type"] == "mcp_app.card"]
    listing = rpc.call("mcp_app.list", {"session_id": session_id})
    [listed] = listing["cards"]
    [page] = listing["pages"]
    assert shown == {"card": listed, "page": page}
    assert (listed["tool_call_id"], listed["server"], listed["tool"]) == (
        "call-1",
        "Company CRM",
        "find_contact",
    )
    assert listed["page_id"] == page["id"]
    assert page["html"] == PAGE
    # Only https origins the app named reach its page's policy.
    assert page["connect_domains"] == ["https://api.crm.example"]
    assert page["resource_domains"] == ["https://cdn.crm.example"]
    assert listed["tool_input"] == {"name": "Priya"}
    # What the server answered, as it answered it: the app reads its own result.
    assert listed["tool_result"] == {"content": [{"type": "text", "text": '{"name":"Priya"}'}]}


def test_an_apps_page_is_kept_and_listed_once_for_all_its_cards(
    app_rpc: tuple[Rpc, AppServer], fake_openai: FakeOpenAI
) -> None:
    rpc, _ = app_rpc
    saved = _connect(rpc)
    session_id, _ = _find_priya(rpc, fake_openai, saved)
    _effect(fake_openai, "read")
    fake_openai.reply(
        ToolCall(
            "apps_api_call",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "find_contact",
                "arguments": {"name": "Arjun"},
            },
            call_id="call-2",
        )
    )
    fake_openai.reply("Here's Arjun.")
    rpc.submit(session_id, "And Arjun")

    listing = rpc.call("mcp_app.list", {"session_id": session_id})

    assert [card["tool_call_id"] for card in listing["cards"]] == ["call-1", "call-2"]
    assert len(listing["pages"]) == 1
    assert {card["page_id"] for card in listing["cards"]} == {listing["pages"][0]["id"]}
    with closing(sqlite3.connect(paths.database())) as database:
        assert database.execute("SELECT COUNT(*) FROM mcp_app_pages").fetchone() == (1,)


def test_the_apps_own_calls_run_reads_after_a_click_and_send_changes_to_the_chat(
    app_rpc: tuple[Rpc, AppServer], fake_openai: FakeOpenAI
) -> None:
    rpc, server = app_rpc
    session_id, _ = _find_priya(rpc, fake_openai, _connect(rpc))
    [card] = rpc.call("mcp_app.list", {"session_id": session_id})["cards"]
    ask = {"card_id": card["id"], "name": "find_contact", "arguments": {"name": "Arjun"}}

    with pytest.raises(RpcError, match="only after a click"):
        rpc.call("mcp_app.call_tool", {**ask, "user_activated": False})
    _effect(fake_openai, "read")
    answered = rpc.call("mcp_app.call_tool", {**ask, "user_activated": True})
    assert answered["result"] == {"content": [{"type": "text", "text": '{"name":"Priya"}'}]}

    _effect(fake_openai, "change")
    with pytest.raises(RpcError, match="Ask Atlas in the chat"):
        rpc.call(
            "mcp_app.call_tool",
            {**ask, "name": "update_contact", "user_activated": True},
        )
    with pytest.raises(RpcError, match="doesn't offer that"):
        rpc.call("mcp_app.call_tool", {**ask, "name": "delete_everything", "user_activated": True})
    called = [
        json.loads(r.content)["params"]["name"]
        for r in server.requests
        if json.loads(r.content)["method"] == "tools/call"
    ]
    # The run's read, then the app's one read: nothing else reached the server.
    assert called == ["find_contact", "find_contact"]


def test_an_app_that_keeps_asking_is_held_to_a_few_calls_a_minute(
    app_rpc: tuple[Rpc, AppServer], fake_openai: FakeOpenAI
) -> None:
    rpc, server = app_rpc
    session_id, _ = _find_priya(rpc, fake_openai, _connect(rpc))
    [card] = rpc.call("mcp_app.list", {"session_id": session_id})["cards"]
    ask = {
        "card_id": card["id"],
        "name": "find_contact",
        "arguments": {"name": "Arjun"},
        "user_activated": True,
    }
    for _ in range(MOST_CALLS):
        _effect(fake_openai, "read")
        rpc.call("mcp_app.call_tool", ask)
    checks = len(fake_openai.requests)

    with pytest.raises(RpcError, match="too many"):
        rpc.call("mcp_app.call_tool", ask)

    # Refused before Atlas's effect check or the server: nothing was spent on it.
    assert len(fake_openai.requests) == checks
    called = [r for r in server.requests if json.loads(r.content)["method"] == "tools/call"]
    assert len(called) == 1 + MOST_CALLS


def test_cards_whose_apps_went_quiet_leave_no_calls_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas.api import mcp_app_cards

    recent: dict[str, object] = {}
    monkeypatch.setattr(mcp_app_cards, "_recent", recent)

    mcp_app_cards.admit_call("quiet", 1_000.0)
    mcp_app_cards.admit_call("busy", 1_061.0)

    assert list(recent) == ["busy"]


def test_a_tool_with_no_app_shows_none(
    app_rpc: tuple[Rpc, AppServer], fake_openai: FakeOpenAI
) -> None:
    rpc, server = app_rpc
    del server.tools[0]["_meta"]
    session_id, events = _find_priya(rpc, fake_openai, _connect(rpc))

    assert [e for e in events if e["type"] == "mcp_app.card"] == []
    assert rpc.call("mcp_app.list", {"session_id": session_id}) == {"cards": [], "pages": []}
