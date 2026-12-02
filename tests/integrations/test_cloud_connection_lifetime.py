"""Cloud input survives an expired idle connection without speculative action replay."""

import asyncio
import json

import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Asker

pytestmark = pytest.mark.anyio


async def test_browser_input_uses_a_fresh_connection_instead_of_an_idle_socket() -> None:
    received: list[tuple[int, str]] = []
    connections = 0
    handlers: set[asyncio.Task[None]] = set()

    async def server(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        connection = connections
        requests = 0
        task = asyncio.current_task()
        assert task is not None
        handlers.add(task)
        try:
            while request := await reader.readline():
                path = request.decode().split()[1]
                headers: dict[str, str] = {}
                while (line := await reader.readline()) != b"\r\n":
                    key, value = line.decode().split(":", 1)
                    headers[key.lower()] = value.strip()
                await reader.readexactly(int(headers.get("content-length", "0")))
                received.append((connection, path))
                requests += 1
                if requests > 1:
                    # Model the server's idle close arriving after the client's reuse check.
                    break
                body = json.dumps(
                    {"url": "https://example.com/article", "title": "Article", "snapshot": "Read"}
                    if path == "/browser/click"
                    else {}
                ).encode()
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                    + str(len(body)).encode()
                    + b"\r\n\r\n"
                    + body
                )
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()
            handlers.discard(task)

    listener = await asyncio.start_server(server, "127.0.0.1", 0)
    port = listener.sockets[0].getsockname()[1]
    computer = CloudComputer(f"http://127.0.0.1:{port}", "test-key")
    try:
        page = await computer.click(7, Asker("sales-chat", "chat", "sales-task", 1))
    finally:
        await computer.aclose()
        listener.close()
        await listener.wait_closed()
        if handlers:
            await asyncio.gather(*handlers)
    assert page.url == "https://example.com/article"
    assert [path for _, path in received] == ["/tasks/claim", "/browser/click"]
    assert received[0][0] != received[1][0]
