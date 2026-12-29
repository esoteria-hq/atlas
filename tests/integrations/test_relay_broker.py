"""RelayBroker RPC transport failures and cancellations map to NotRouted without leaking pending
requests."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
import websockets
from websockets.frames import Close

from atlas.integrations import relay_broker
from atlas.integrations.relay_broker import RelayBroker
from atlas.integrations.route_broker import NotRouted
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio


class _FakeRelaySocket:
    def __init__(self, *, send_error: Exception | None = None) -> None:
        self._send_error = send_error
        self.sent = asyncio.Event()
        self._closed = asyncio.Event()

    def __aiter__(self) -> AsyncIterator[str]:
        return self._frames()

    async def _frames(self) -> AsyncIterator[str]:
        yield json.dumps({"type": "hello", "public_url": "https://hooks.example.com"})
        await self._closed.wait()

    async def send(self, _: str) -> None:
        self.sent.set()
        if self._send_error is not None:
            raise self._send_error

    async def close(self) -> None:
        self._closed.set()


@asynccontextmanager
async def _running_broker(
    monkeypatch: pytest.MonkeyPatch, ws: _FakeRelaySocket
) -> AsyncGenerator[RelayBroker]:
    @asynccontextmanager
    async def fake_connect(*_: Any, **__: Any) -> AsyncGenerator[_FakeRelaySocket]:
        yield ws

    monkeypatch.setattr(relay_broker.websockets, "connect", fake_connect)
    connected = asyncio.Event()
    broker = RelayBroker(
        "wss://relay.example.com/ws/relay",
        "token-1",
        on_connected=connected.set,
    )
    runner = asyncio.create_task(broker.run())
    try:
        await asyncio.wait_for(connected.wait(), timeout=HANG_GUARD)
        yield broker
    finally:
        await broker.close()
        await runner


async def test_route_converts_websocket_exception_to_not_routed_without_leaking_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = _FakeRelaySocket(
        send_error=websockets.exceptions.ConnectionClosedError(Close(1006, "gone"), None)
    )
    async with _running_broker(monkeypatch, ws) as broker:
        with pytest.raises(NotRouted):
            await broker.route("linear", "a" * 32, "conn-1")
        assert broker._pending == {}  # pyright: ignore[reportPrivateUsage] - verifies no leak


async def test_cancelled_route_cleans_up_pending_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = _FakeRelaySocket()
    async with _running_broker(monkeypatch, ws) as broker:
        task = asyncio.create_task(broker.route("linear", "a" * 32, "conn-1"))
        await ws.sent.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert broker._pending == {}  # pyright: ignore[reportPrivateUsage] - verifies no leak


async def test_gmail_raises_not_routed_when_relay_is_not_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_wait_for = asyncio.wait_for

    def fast_wait_for(awaitable: Any, timeout: float | None) -> Any:
        bounded = min(timeout, 0.01) if timeout is not None else None
        return real_wait_for(awaitable, timeout=bounded)

    monkeypatch.setattr(relay_broker.asyncio, "wait_for", fast_wait_for)
    broker = RelayBroker("wss://relay.example.com/ws/relay", "token-1")

    with pytest.raises(NotRouted):
        await broker.gmail("a" * 32, "conn-1", "token")
