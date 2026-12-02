import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from atlas.integrations import mcp
from tests.waits import HANG_GUARD


class OpenStream(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'data: {"jsonrpc":"2.0","id":2,"result":{"tools":[]}}\n\n'
        await asyncio.Event().wait()

    async def aclose(self) -> None:
        self.closed = True


def test_tool_list_finishes_when_its_sse_answer_arrives_without_waiting_for_stream_eof() -> None:
    stream = OpenStream()

    def respond(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content)
        if body["method"] == "tools/list":
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)
        if body["method"] == "notifications/initialized":
            return httpx.Response(202)
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}},
            },
        )

    async def request() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            tools = await asyncio.wait_for(
                mcp.list_tools(client, "https://tools.example/mcp", "", server="Test MCP"),
                HANG_GUARD,
            )
            assert tools == []

    asyncio.run(request())
    assert stream.closed


def test_valid_structured_output_does_not_require_parsing_accompanying_text() -> None:
    nested = "[" * 10000 + "0" + "]" * 10000

    def respond(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content)
        result: dict[str, Any] = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}
        if body["method"] == "tools/call":
            result = {
                "structuredContent": {"name": "Priya"},
                "content": [{"type": "text", "text": nested}],
            }
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body.get("id"), "result": result})

    async def request() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert await mcp.call_tool(
                client, "https://tools.example/mcp", "", "find_contact", {}, server="Test MCP"
            ) == {"name": "Priya"}

    asyncio.run(request())
