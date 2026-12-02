"""An httpx client in the engine keeps handing out connections however many of its requests were
cut off mid-flight (ESO-419): a deadline or a Stop that lands just as a new connection opens, just
as a response closes, while a request waits for the connection the pool opened for it, or while it
closes an expired one. A request that changes something and is cut off before it is sent is never
sent."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, cast

import httpcore
import httpx
import pytest
from httpcore._async import http11

from atlas.integrations.providers import Provider, Providers, providers_from_config
from tests.fakes.key_file import hold_clients

pytestmark = pytest.mark.anyio

# httpx's default pool size: every connection one Google client may hold at once.
POOL = 100


@dataclass
class _Heard:
    """What the server was asked, each request by its method."""

    methods: list[str] = field(default_factory=list[str])

    async def answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        first = await reader.readline()
        if first:
            self.methods.append(first.split(b" ")[0].decode())
        while (await reader.readline()) not in (b"\r\n", b""):
            pass
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()
        writer.close()


async def _after_cut_offs(
    monkeypatch: pytest.MonkeyPatch,
    cut_off: Callable[[Provider, str], Awaitable[None]],
    heard: _Heard | None = None,
    times: int = POOL,
) -> str:
    """What a fresh Google call reads after `cut_off` ran `times` times, by default more than the
    pool holds."""
    hold_clients(monkeypatch, "google")
    server = await asyncio.start_server((heard or _Heard()).answer, "127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
    providers: Providers = providers_from_config()
    google = providers.get("google")
    assert google is not None
    try:
        for _ in range(times):
            cutting = asyncio.ensure_future(cut_off(google, url))
            with pytest.raises(asyncio.CancelledError):
                await cutting
        return (await google.http.get(url)).text
    finally:
        await providers.aclose()
        server.close()


def _cut_off_as_it_connects(method: str) -> Callable[[Provider, str], Awaitable[None]]:
    async def cut_off(google: Provider, url: str) -> None:
        task = asyncio.current_task()
        assert task is not None

        async def traced(event: str, _: dict[str, Any]) -> None:
            if event == "connection.connect_tcp.complete":
                # The connection is open and nothing is sent yet, so the cut-off lands there.
                task.cancel()

        await google.http.request(method, url, content=b"{}", extensions={"trace": traced})

    return cut_off


async def test_a_google_call_goes_through_after_more_cut_offs_as_responses_close_than_it_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def cut_off_as_it_closes(google: Provider, url: str) -> None:
        task = asyncio.current_task()
        assert task is not None
        async with google.http.stream("GET", url) as response:
            async for _ in response.aiter_raw():
                # The body's last bytes are in, so the cut-off lands as the response closes.
                task.cancel()

    assert await _after_cut_offs(monkeypatch, cut_off_as_it_closes) == "ok", (
        "a fresh Google call still gets a connection"
    )


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_a_google_call_goes_through_after_more_cut_offs_as_connections_open_than_it_holds(
    monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    assert await _after_cut_offs(monkeypatch, _cut_off_as_it_connects(method)) == "ok", (
        "a fresh Google call still gets a connection"
    )


async def test_a_write_cut_off_before_it_is_sent_never_reaches_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    heard = _Heard()

    # Few enough that the pool never fills, whatever the cut-offs leave behind.
    await _after_cut_offs(monkeypatch, _cut_off_as_it_connects("POST"), heard, times=5)

    assert heard.methods == ["GET"], "only the fresh call reached the server, no cut-off write"


async def _answer_slowly_then_close(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    while (await reader.readline()) not in (b"\r\n", b""):
        pass
    await asyncio.sleep(0.2)
    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
    await writer.drain()
    writer.close()


async def _fresh_call(client: httpx.AsyncClient, url: str) -> str:
    """What a fresh call reads, or PoolTimeout once the pool has no connection to give (after
    httpx's default wait for one)."""
    try:
        return (await client.get(url)).text
    except httpx.PoolTimeout:
        return "PoolTimeout"


async def test_a_call_goes_through_after_a_queued_call_is_cut_off_as_its_connection_opens() -> None:
    """Two calls on a pool of one, cut off together (one deadline, or a Stop over a run's parallel
    calls): the pool opens a connection for the queued one as the first one ends, and the cut-off
    lands before the queued one runs."""
    server = await asyncio.start_server(_answer_slowly_then_close, "127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
    client = httpx.AsyncClient(limits=httpx.Limits(max_connections=1))
    queued: asyncio.Task[httpx.Response] | None = None
    first_sent = asyncio.Event()

    async def traced(event: str, _: dict[str, Any]) -> None:
        if event == "http11.send_request_headers.started":
            first_sent.set()

    async def first() -> None:
        await client.get(url, extensions={"trace": traced})
        assert queued is not None
        queued.cancel()

    try:
        running = asyncio.ensure_future(first())
        # The first call holds the pool's one connection, so the second one queues behind it.
        await first_sent.wait()
        queued = asyncio.ensure_future(client.post(url, content=b"{}"))
        await asyncio.gather(running, queued, return_exceptions=True)
        assert queued.cancelled(), "the queued call was cut off before it ran"

        assert await _fresh_call(client, url) == "ok", "a fresh call still gets a connection"
    finally:
        await client.aclose()
        server.close()


async def _answer_and_keep_open(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Answers each request and keeps the connection open, as a server that allows keep-alive."""
    while True:
        first = await reader.readline()
        if not first:
            break
        length = 0
        while (line := await reader.readline()) not in (b"\r\n", b""):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        await reader.readexactly(length)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()
    writer.close()


async def test_a_call_goes_through_after_cut_offs_as_expired_connections_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A call that finds an expired connection in the pool opens a new one for itself, then closes
    the expired one before it goes on; a cut-off that lands while it closes still gives the new one
    back, and the write it was to make is never sent."""
    server = await asyncio.start_server(_answer_and_keep_open, "127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
    client = httpx.AsyncClient(limits=httpx.Limits(max_connections=3, keepalive_expiry=1))
    # httpcore's clock for keep-alive, which the test moves past a connection's expiry.
    now = [0.0]
    monkeypatch.setattr(http11, "time", SimpleNamespace(monotonic=lambda: now[0]))
    pool = cast(httpcore.AsyncConnectionPool, client._transport._pool)  # pyright: ignore[reportPrivateUsage,reportAttributeAccessIssue,reportUnknownMemberType] - httpx's transport keeps its httpcore pool private
    sent: list[str] = []

    async def cut_off_as_the_expired_one_closes() -> None:
        task = asyncio.current_task()
        assert task is not None
        for connection in pool.connections:
            closing = connection.aclose

            async def aclose(closing: Callable[[], Awaitable[None]] = closing) -> None:
                task.cancel()
                await closing()

            connection.aclose = aclose

        async def traced(event: str, _: dict[str, Any]) -> None:
            if event == "http11.send_request_headers.started":
                sent.append(event)

        await client.post(url, content=b"{}", extensions={"trace": traced})

    try:
        for _ in range(3):
            # A call that leaves its connection idle in the pool, until it expires.
            assert (await client.get(url)).text == "ok"
            now[0] += 2
            cutting = asyncio.ensure_future(cut_off_as_the_expired_one_closes())
            with pytest.raises(asyncio.CancelledError):
                await cutting

        assert sent == [], "no cut-off write was sent"
        assert await _fresh_call(client, url) == "ok", "a fresh call still gets a connection"
    finally:
        await client.aclose()
        server.close()
