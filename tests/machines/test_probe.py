"""Machine probes and idle controls reuse a pooled HTTP client and TCP keep-alive connections."""

import asyncio
import json

import pytest

from atlas.machines import probe as probe_module
from atlas.machines.probe import Activity, HttpIdleControl, close_probe_client, probe, quiesce

pytestmark = pytest.mark.anyio


async def test_probes_and_idle_control_reuse_a_pooled_keepalive_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connections = 0
    requests: list[tuple[int, str]] = []
    handlers: set[asyncio.Task[None]] = set()

    async def server(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        conn_id = connections
        task = asyncio.current_task()
        assert task is not None
        handlers.add(task)
        try:
            while first_line := await reader.readline():
                path = first_line.decode().split()[1]
                headers: dict[str, str] = {}
                while (line := await reader.readline()) != b"\r\n":
                    key, value = line.decode().split(":", 1)
                    headers[key.lower()] = value.strip()
                length = int(headers.get("content-length", "0"))
                if length:
                    await reader.readexactly(length)
                requests.append((conn_id, path))
                payload = (
                    {"idle_for": 12.5, "sleeping": False}
                    if path == "/activity"
                    else {"prepared": True}
                    if path == "/machine/prepare-sleep"
                    else {"released": True}
                )
                body = json.dumps(payload).encode()
                writer.write(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Connection: keep-alive\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
                )
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()
            handlers.discard(task)

    listener = await asyncio.start_server(server, "127.0.0.1", 0)
    port = listener.sockets[0].getsockname()[1]
    monkeypatch.setattr(probe_module, "SERVICE_PORT", port)
    control = HttpIdleControl()
    try:
        assert await probe("127.0.0.1", "secret") == Activity(idle_for=12.5, sleeping=False)
        assert await probe("127.0.0.1", "secret") == Activity(idle_for=12.5, sleeping=False)
        assert await control.prepare("127.0.0.1", "secret", 12.5) is True
        assert await control.resume("127.0.0.1", "secret") is True
        assert await quiesce("127.0.0.1", "secret") is True
    finally:
        await close_probe_client()
        listener.close()
        await listener.wait_closed()
        if handlers:
            await asyncio.gather(*handlers)

    assert [path for _, path in requests] == [
        "/activity",
        "/activity",
        "/machine/prepare-sleep",
        "/machine/resume",
        "/machine/quiesce",
    ]
    assert connections == 1
