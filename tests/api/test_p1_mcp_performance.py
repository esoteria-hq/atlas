"""MCP session reuse, credential isolation, expiry retry, and short tool-contract TTL."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx

from atlas.api.app import create_app
from atlas.integrations import mcp
from atlas.integrations.providers import Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_custom_mcp import Server, connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent


def test_mcp_reuses_session_per_token_and_recovers_from_404_expiry() -> None:
    methods: list[tuple[str, str | None, str | None]] = []
    sessions = 0
    expired_sessions: set[str] = set()

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal sessions
        body = json.loads(request.content)
        method = body["method"]
        auth = request.headers.get("authorization")
        sid = request.headers.get("mcp-session-id")
        methods.append((method, auth, sid))
        if method == "initialize":
            sessions += 1
            return httpx.Response(
                200,
                headers={"mcp-session-id": f"sess-{sessions}"},
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                    },
                },
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if sid in expired_sessions:
            return httpx.Response(404, text="session expired")
        if method == "tools/call":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {"content": [{"type": "text", "text": json.dumps({"ok": True})}]},
                },
            )
        return httpx.Response(400)

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            first = await mcp.call_tool(
                client, "https://mcp.example/mcp", "tok-a", "ping", {}, server="Test"
            )
            second = await mcp.call_tool(
                client, "https://mcp.example/mcp", "tok-a", "ping", {}, server="Test"
            )
            other = await mcp.call_tool(
                client, "https://mcp.example/mcp", "tok-b", "ping", {}, server="Test"
            )
            assert first == second == other == {"ok": True}

            # Expire sess-1; next call with tok-a must re-initialize and succeed.
            expired_sessions.add("sess-1")
            recovered = await mcp.call_tool(
                client, "https://mcp.example/mcp", "tok-a", "ping", {}, server="Test"
            )
            assert recovered == {"ok": True}

    asyncio.run(exercise())

    inits = [m for m in methods if m[0] == "initialize"]
    assert len(inits) == 3  # tok-a initial, tok-b separate, tok-a after 404 expiry
    calls = [m for m in methods if m[0] == "tools/call"]
    assert calls[0][2] == "sess-1"
    assert calls[1][2] == "sess-1"
    assert calls[2][2] == "sess-2"  # distinct token never shares tok-a's session
    assert calls[3][2] == "sess-1"  # failed with 404
    assert calls[4][2] == "sess-3"  # retried on fresh session


def test_custom_mcp_skips_redundant_tools_list_within_ttl_and_refreshes_after(
    fake_openai: FakeOpenAI,
) -> None:
    clock = MovableClock(datetime(2026, 11, 1, 10, tzinfo=UTC))
    server = Server()
    providers = Providers(
        custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
    )
    app = create_app(
        providers=providers,
        openai=fake_openai.client(),
        clock=clock,
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        custom_rpc = Rpc(socket)
        saved = connect(custom_rpc)
        server.requests.clear()

        def call_once() -> None:
            fake_openai.reply(
                json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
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

        call_once()
        call_once()
        lists_within_ttl = [
            r for r in server.requests if json.loads(r.content)["method"] == "tools/list"
        ]
        inits_within_ttl = [
            r for r in server.requests if json.loads(r.content)["method"] == "initialize"
        ]
        assert len(lists_within_ttl) == 1
        assert len(inits_within_ttl) == 0  # session from connect() was reused

        clock.now += timedelta(seconds=61)
        call_once()
        lists_after_ttl = [
            r for r in server.requests if json.loads(r.content)["method"] == "tools/list"
        ]
        assert len(lists_after_ttl) == 2
