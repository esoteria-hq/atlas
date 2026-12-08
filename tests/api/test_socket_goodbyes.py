"""A desktop socket that goes away ends quietly: the chat socket's writer and the Screen's relay
stop when their window has closed, instead of logging an ASGI error for each closed window."""

import asyncio
import io
import logging
from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect

from atlas import log_lines
from atlas.api.auth import OpenSockets, RequireProfileToken
from atlas.api.screen_ws import (
    _pump,  # pyright: ignore[reportPrivateUsage] - the test drives the screen socket's pump alone
)
from atlas.api.ws import (
    _write,  # pyright: ignore[reportPrivateUsage] - the test drives the chat socket's writer alone
)
from atlas.bearer import UNFINISHED_HANDSHAKE

pytestmark = pytest.mark.anyio


class _Gone:
    async def send_text(self, _text: str) -> None:
        raise WebSocketDisconnect(code=1006)

    async def send_bytes(self, _data: bytes) -> None:
        await asyncio.Event().wait()

    async def receive(self) -> dict[str, Any]:
        return {"type": "websocket.disconnect", "code": 1006}

    async def close(self, code: int = 1000) -> None:
        raise WebSocketDisconnect(code=1006)


class _OneFrame:
    def __init__(self) -> None:
        self.frames = ['{"jsonrpc": "2.0"}']

    async def next_frame(self) -> str | None:
        return self.frames.pop() if self.frames else None


class _Screen:
    def __init__(self) -> None:
        self.closed = False

    async def receive(self) -> bytes:
        await asyncio.Event().wait()
        return b""

    async def send(self, _data: bytes) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


async def test_the_chat_sockets_writer_ends_quietly_once_its_window_has_closed() -> None:
    await _write(_Gone(), _OneFrame())  # pyright: ignore[reportArgumentType] - stand-ins with only what the writer calls


async def test_a_socket_refused_for_want_of_the_token_is_no_error_in_the_log() -> None:
    # uvicorn logs "ASGI callable returned without completing handshake." after any refused
    # WebSocket.
    stream = io.StringIO()
    handler = log_lines.configure(stream, profile="test")
    uvicorn_errors = logging.getLogger("uvicorn.error")
    sent: list[dict[str, Any]] = []

    async def refused_socket() -> None:
        scope: dict[str, Any] = {
            "type": "websocket",
            "path": "/ws",
            "extensions": {"websocket.http.response": {}},
        }

        async def receive() -> dict[str, Any]:
            return {"type": "websocket.connect"}

        async def send(message: Any) -> None:
            sent.append(message)

        await RequireProfileToken(_never_reached, sockets=OpenSockets())(scope, receive, send)
        uvicorn_errors.error(UNFINISHED_HANDSHAKE)

    async def broken_socket() -> None:
        uvicorn_errors.error(UNFINISHED_HANDSHAKE)

    try:
        await asyncio.create_task(refused_socket())
        assert sent[0]["status"] == 401
        assert UNFINISHED_HANDSHAKE not in stream.getvalue()
        await asyncio.create_task(broken_socket())
        assert UNFINISHED_HANDSHAKE in stream.getvalue()
    finally:
        logging.getLogger().removeHandler(handler)


async def _never_reached(_scope: Any, _receive: Any, _send: Any) -> None:
    raise AssertionError("a socket without the token reached the app")


async def test_the_screen_relay_ends_quietly_once_its_window_has_closed() -> None:
    screen = _Screen()

    await _pump(_Gone(), screen)  # pyright: ignore[reportArgumentType] - stand-ins with only what the pump calls

    assert screen.closed
