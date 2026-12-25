"""WebSocket disconnect races across every engine socket endpoint."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from fastapi import FastAPI, WebSocket
from starlette.types import ASGIApp, Message, Scope
from starlette.websockets import WebSocketDisconnect, WebSocketDisconnected, WebSocketState
from uvicorn.protocols.utils import ClientDisconnected

from atlas.api import auth, device_ws, voice_call_ws, voice_ws
from atlas.api.app import create_app
from atlas.api.device_ws import (
    _SocketLine,  # pyright: ignore[reportPrivateUsage] - verifies WebSocketDisconnect turns into LineLost
    add_device_routes,
)
from atlas.api.mac_route_ws import MacRouteRelay, add_mac_route
from atlas.api.screen_ws import add_screen_routes
from atlas.devices.devices import Devices, LineLost
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.store.db import connect
from tests.api.rep_client import REP_TOKEN
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_stt import ScriptedSpeechToText
from tests.fakes.fake_tunnel_endpoint import FakeTunnelEndpoint

pytestmark = pytest.mark.anyio


def _ws_scope(
    path: str,
    *,
    query_string: bytes = b"",
    token: str | None = REP_TOKEN,
) -> Scope:
    headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
    if token is not None:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    return {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "scheme": "ws",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query_string,
        "root_path": "",
        "headers": headers,
        "subprotocols": [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
        "state": {},
    }


async def _run_asgi_ws(
    app: ASGIApp,
    scope: Scope,
    incoming: list[Message],
    on_send: Callable[[Message], Awaitable[None]],
) -> None:
    queue: asyncio.Queue[Message] = asyncio.Queue()
    for message in incoming:
        queue.put_nowait(message)

    async def receive() -> Message:
        return await queue.get()

    await app(scope, receive, on_send)


async def test_chat_ws_handles_writer_disconnect_before_next_receive_text(
    fake_openai: FakeOpenAI,
) -> None:
    auth.save_token(REP_TOKEN)
    app = create_app(openai=fake_openai.client(), run_briefs=False)
    send_failed = asyncio.Event()
    incoming: asyncio.Queue[Message] = asyncio.Queue()
    incoming.put_nowait({"type": "websocket.connect"})
    incoming.put_nowait(
        {"type": "websocket.receive", "text": '{"jsonrpc":"2.0","id":1,"method":"ping"}'}
    )

    async def receive() -> Message:
        if incoming.empty():
            await send_failed.wait()
            return {"type": "websocket.receive", "text": '{"jsonrpc":"2.0","id":2,"method":"ping"}'}
        return await incoming.get()

    async def send(message: Message) -> None:
        if message["type"] == "websocket.send":
            send_failed.set()
            raise ClientDisconnected()

    await app(_ws_scope("/ws"), receive, send)
    assert send_failed.is_set()


async def test_open_sockets_closing_before_accept_does_not_crash_handshake() -> None:
    sockets = auth.OpenSockets()
    app = FastAPI()
    received_disconnect = asyncio.Event()

    @app.websocket("/probe")
    async def probe(socket: WebSocket) -> None:
        await auth.accept_with_bearer(socket)
        try:
            await socket.receive_text()
        except (WebSocketDisconnect, WebSocketDisconnected):
            received_disconnect.set()

    connect_ready = asyncio.Event()
    calls = 0

    async def receive() -> Message:
        nonlocal calls
        calls += 1
        if calls == 1:
            await connect_ready.wait()
            return {"type": "websocket.connect"}
        return {"type": "websocket.disconnect", "code": 1006}

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    carrying = asyncio.create_task(
        sockets.carry(app, _ws_scope("/probe", token=None), receive, send)
    )
    await asyncio.sleep(0)
    sockets.close_all()
    connect_ready.set()
    await carrying

    assert received_disconnect.is_set()
    assert any(m["type"] == "websocket.close" and m["code"] == auth.TOKEN_ENDED for m in sent)


@pytest.mark.parametrize("fail_on_send_number", [1, 2], ids=["hello_ready", "timezone_ready"])
async def test_device_ws_handles_disconnect_during_device_ready_send(
    fail_on_send_number: int,
) -> None:
    with closing(connect()) as database:
        devices = Devices(database)
        app = FastAPI()
        add_device_routes(app, devices)

        sends = 0

        async def send(message: Message) -> None:
            nonlocal sends
            if message["type"] == "websocket.send":
                sends += 1
                if sends == fail_on_send_number:
                    raise ClientDisconnected()

        incoming: list[Message] = [
            {"type": "websocket.connect"},
            {
                "type": "websocket.receive",
                "text": (
                    '{"type":"hello","device_id":"mac-1","name":"MacBook",'
                    '"platform":"macos","connectors":[]}'
                ),
            },
            {"type": "websocket.receive", "text": '{"type":"timezone","timezone":"UTC"}'},
            {"type": "websocket.disconnect", "code": 1006},
        ]

        await _run_asgi_ws(app, _ws_scope("/device", token=None), incoming, send)

        assert devices.on_line() == frozenset()


async def test_device_socket_line_send_turns_websocket_disconnect_into_line_lost() -> None:
    async def receive() -> Message:
        return {"type": "websocket.connect"}

    async def send(message: Message) -> None:
        if message["type"] == "websocket.send":
            raise ClientDisconnected()

    socket = WebSocket(_ws_scope("/device", token=None), receive, send)
    await socket.accept()
    line = _SocketLine(socket)

    with pytest.raises(LineLost):
        await line.send(device_ws.DeviceReady())


async def test_device_ws_bad_frame_close_handles_already_gone_peer() -> None:
    with closing(connect()) as database:
        devices = Devices(database)
        app = FastAPI()
        add_device_routes(app, devices)

        async def send(message: Message) -> None:
            if message["type"] == "websocket.close":
                raise ClientDisconnected()

        incoming: list[Message] = [
            {"type": "websocket.connect"},
            {"type": "websocket.receive", "text": "not-json"},
        ]

        await _run_asgi_ws(app, _ws_scope("/device", token=None), incoming, send)


async def test_voice_ws_handles_websocket_disconnected_after_partial_send_failure() -> None:
    stt = ScriptedSpeechToText(text="Hi Sarah", partials=["Hi"])
    app = FastAPI()
    voice_ws.add_voice_routes(app, stt, lambda: datetime(2026, 12, 8, tzinfo=UTC))
    incoming: list[Message] = [
        {"type": "websocket.connect"},
        {"type": "websocket.receive", "text": '{"type":"start","take_id":"take-1"}'},
        {"type": "websocket.receive", "bytes": b"\x01\x00"},
        {"type": "websocket.receive", "text": '{"type":"stop"}'},
    ]

    async def receive() -> Message:
        if incoming:
            return incoming.pop(0)
        await asyncio.Event().wait()
        raise AssertionError

    async def send(message: Message) -> None:
        if message["type"] == "websocket.send":
            raise ClientDisconnected()

    await app(_ws_scope("/voice/dictate", token=None), receive, send)


async def test_voice_call_ws_handles_websocket_disconnected_on_receive() -> None:
    class AlreadyGoneSocket:
        scope: dict[str, object] = {}
        client_state = WebSocketState.DISCONNECTED
        application_state = WebSocketState.DISCONNECTED

        async def accept(self, subprotocol: str | None = None) -> None:
            pass

        async def receive(self) -> Message:
            raise WebSocketDisconnected(
                'Cannot call "receive" once a disconnect message has been received.'
            )

    serve = voice_call_ws._serve  # pyright: ignore[reportPrivateUsage] - exercises disconnect handling at the socket boundary
    await serve(cast(WebSocket, AlreadyGoneSocket()), cast(Any, object()))


async def test_screen_ws_handles_viewer_disconnect_during_open_screen_failure() -> None:
    class FailingCloudComputer:
        async def open_screen(self, _ticket: str) -> Any:
            raise CloudComputerError("bad ticket")

    app = FastAPI()
    add_screen_routes(app, cast(CloudComputer, FailingCloudComputer()))

    async def send(message: Message) -> None:
        if message["type"] == "websocket.close":
            raise ClientDisconnected()

    incoming: list[Message] = [{"type": "websocket.connect"}]

    await _run_asgi_ws(
        app,
        _ws_scope("/screen", query_string=b"ticket=expired", token=None),
        incoming,
        send,
    )


async def test_mac_route_ws_close_handles_already_gone_peer() -> None:
    tunnel = FakeTunnelEndpoint()
    relay = MacRouteRelay(tunnel.open)
    app = FastAPI()
    add_mac_route(app, relay)
    hold_receive = asyncio.Event()
    calls = 0

    async def receive() -> Message:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"type": "websocket.connect"}
        await hold_receive.wait()
        return {"type": "websocket.disconnect", "code": 1006}

    async def send(message: Message) -> None:
        if message["type"] == "websocket.close":
            raise ClientDisconnected()

    task = asyncio.create_task(app(_ws_scope("/mac-route", token=None), receive, send))
    await asyncio.to_thread(tunnel.wait_until_attached)
    tunnel.ends()
    await task

    assert not relay.carrying


async def test_mac_route_resume_close_handles_already_gone_peer() -> None:
    tunnel = FakeTunnelEndpoint()
    relay = MacRouteRelay(tunnel.open)
    app = FastAPI()
    add_mac_route(app, relay)
    hold_first = asyncio.Event()
    first_calls = 0

    async def first_receive() -> Message:
        nonlocal first_calls
        first_calls += 1
        if first_calls == 1:
            return {"type": "websocket.connect"}
        await hold_first.wait()
        return {"type": "websocket.disconnect", "code": 1006}

    async def noop_send(_message: Message) -> None:
        pass

    first = asyncio.create_task(app(_ws_scope("/mac-route", token=None), first_receive, noop_send))
    await asyncio.to_thread(tunnel.wait_until_attached)
    try:

        async def drop_on_close(message: Message) -> None:
            if message["type"] == "websocket.close":
                raise ClientDisconnected()

        await _run_asgi_ws(
            app,
            _ws_scope("/mac-route", query_string=b"resume=1", token=None),
            [{"type": "websocket.connect"}],
            drop_on_close,
        )
    finally:
        hold_first.set()
        await first
