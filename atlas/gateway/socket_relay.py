"""Relays one HTTP request or WebSocket to a profile's Unix socket, credential included.

The profile checks the token again (`atlas.api.auth`); the gateway has already put the profile's
own in place of a Device's key (`atlas.gateway.credentials`).
"""

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import httpx
from starlette.responses import Response
from starlette.types import Receive, Scope, Send
from starlette.websockets import WebSocket, WebSocketState
from websockets.asyncio.client import ClientConnection, unix_connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus
from websockets.typing import Subprotocol

if TYPE_CHECKING:
    from atlas.gateway.registry import Registry

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
}
MAX_SOCKET_MESSAGE = 16 * 2**20
# What a socket's handshake carries to the profile beside its subprotocols: its credential, the
# Device, Account and Plan the gateway named (`atlas.gateway.credentials`), and the host and
# scheme Caddy saw, from which the profile builds a sign-in's return address
# (`sign_in_return.public_url`).
_HANDSHAKE = {
    "authorization",
    "x-atlas-device",
    "x-atlas-device-kind",
    "x-atlas-account-name",
    "x-atlas-plan",
    "x-forwarded-host",
    "x-forwarded-proto",
}
_UNSENDABLE_CLOSE = {1005: 1000, 1006: 1001}  # reserved codes a close frame may not carry


class HttpRelay:
    """One pooled client per profile socket."""

    def __init__(self) -> None:
        self._clients: dict[Path, httpx.AsyncClient] = {}

    async def relay(self, scope: Scope, receive: Receive, send: Send, socket: Path) -> int:
        """Forward the request and stream the answer back; returns the status sent."""
        client = self._client(socket)
        request = client.build_request(
            scope["method"],
            "http://profile" + _target(scope),
            headers=_forwarded_headers(scope),
            content=_body(receive),
            timeout=httpx.Timeout(10.0, read=None, write=1800.0)
            if scope["path"].startswith("/recordings/") and scope["path"].endswith("/audio")
            else httpx.Timeout(10.0, read=None),
        )
        try:
            response = await client.send(request, stream=True)
        except httpx.TransportError:
            await Response(status_code=502)(scope, receive, send)
            return 502
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": response.status_code,
                    "headers": [
                        (name, value)
                        for name, value in response.headers.raw
                        if name.decode("latin-1").lower() not in HOP_BY_HOP
                    ],
                }
            )
            async for chunk in response.aiter_raw():
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            await response.aclose()
        return response.status_code

    async def close(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()

    def _client(self, socket: Path) -> httpx.AsyncClient:
        if socket not in self._clients:
            self._clients[socket] = httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(uds=str(socket)),
                timeout=httpx.Timeout(10.0, read=None),
            )
        return self._clients[socket]


@dataclass(frozen=True)
class GatewayRelay:
    """Shared gateway collaborators for forwarding callbacks to profile Unix sockets."""

    registry: "Registry"
    relay: HttpRelay
    sockets: Path


@dataclass(frozen=True)
class RelayWatch:
    """Optional subprotocol echo and liveness watch for a relayed WebSocket."""

    echo: str | None = None
    ended: asyncio.Event | None = None
    still: Callable[[], bool] | None = None
    check_every: float = 60.0


async def relay_websocket(
    scope: Scope,
    receive: Receive,
    send: Send,
    socket: Path,
    watch: RelayWatch | None = None,
) -> int:
    """Open the profile's socket first, so its refusal reaches the user as the same status; then
    accept with `watch.echo` (the bearer subprotocol the client offered with its key, which the
    profile never saw), else the subprotocol the profile chose, and pump frames both ways until
    one side closes, `watch.ended` is set, or `watch.still`, asked every `watch.check_every`
    seconds, says no: both sides are then closed with 1008, and the client's next try is refused.
    Returns 101, or the status the socket was refused with."""
    opts = watch or RelayWatch()
    user = WebSocket(scope, receive, send)
    try:
        profile = await unix_connect(
            str(socket),
            "ws://profile" + _target(scope),
            subprotocols=[Subprotocol(p) for p in scope.get("subprotocols", [])] or None,
            additional_headers=[
                (name, value) for name, value in _forwarded_headers(scope) if name in _HANDSHAKE
            ],
            max_size=MAX_SOCKET_MESSAGE,
            open_timeout=10,
        )
    except InvalidStatus as refused:
        status = refused.response.status_code
        await user.send_denial_response(Response(status_code=status))
        return status
    except (OSError, InvalidHandshake, TimeoutError):
        await user.send_denial_response(Response(status_code=502))
        return 502
    async with profile:
        await user.accept(subprotocol=opts.echo or profile.subprotocol)
        # A socket nothing can end (the shared key) runs no watch, only the two pumps.
        liveness = (
            None
            if opts.ended is None and opts.still is None
            else _watch(user, profile, opts.ended, opts.still, opts.check_every)
        )
        await _pump(user, profile, liveness)
    return 101


async def _watch(
    user: WebSocket,
    profile: ClientConnection,
    ended: asyncio.Event | None,
    still: Callable[[], bool] | None,
    every: float,
) -> None:
    """Returns, having closed both sides, once the key behind the socket stops working."""
    while True:
        try:
            await asyncio.wait_for((ended or asyncio.Event()).wait(), timeout=every)
        except TimeoutError:
            if still is None or still():
                continue
        await profile.close(code=1008)
        if WebSocketState.DISCONNECTED not in (user.client_state, user.application_state):
            await user.close(code=1008, reason="Signed out")
        return


async def _user_to_profile(user: WebSocket, profile: ClientConnection) -> None:
    try:
        while True:
            message = await user.receive()
            if message["type"] == "websocket.disconnect":
                code = int(message.get("code") or 1000)
                await profile.close(code=_UNSENDABLE_CLOSE.get(code, code))
                return
            if message.get("bytes") is not None:
                await profile.send(cast(bytes, message["bytes"]))
            elif message.get("text") is not None:
                await profile.send(cast(str, message["text"]))
    except ConnectionClosed:
        await asyncio.Future()  # _profile_to_user is closing the user with the profile's code


async def _profile_to_user(user: WebSocket, profile: ClientConnection) -> None:
    try:
        async for message in profile:
            if isinstance(message, bytes):
                await user.send_bytes(message)
            else:
                await user.send_text(message)
    except ConnectionClosed:
        pass
    if WebSocketState.DISCONNECTED not in (user.client_state, user.application_state):
        code = profile.close_code
        await user.close(
            code=1011 if code is None else _UNSENDABLE_CLOSE.get(code, code),
            reason=profile.close_reason or "",
        )


async def _pump(
    user: WebSocket, profile: ClientConnection, watch: Coroutine[Any, Any, None] | None
) -> None:
    tasks = [
        asyncio.create_task(_user_to_profile(user, profile)),
        asyncio.create_task(_profile_to_user(user, profile)),
    ]
    if watch is not None:
        tasks.append(asyncio.create_task(watch))
    done: set[asyncio.Task[None]] = set()
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        # The others end here, also when this socket is itself cancelled; waited for, not
        # gathered, so that cancellation stays its own and its server can tell it apart.
        for task in tasks:
            task.cancel()
        await asyncio.wait(tasks)
        for task in tasks:
            if task not in done and not task.cancelled():
                task.exception()  # how a stopped side ended is not this socket's to report
    for task in done:
        task.result()


def _target(scope: Scope) -> str:
    path = cast(bytes, scope.get("raw_path") or scope["path"].encode()).decode("latin-1")
    query = cast(bytes, scope.get("query_string", b"")).decode("latin-1")
    return f"{path}?{query}" if query else path


def _forwarded_headers(scope: Scope) -> list[tuple[str, str]]:
    return [
        (name.decode("latin-1").lower(), value.decode("latin-1"))
        for name, value in scope.get("headers", [])
        if name.decode("latin-1").lower() not in HOP_BY_HOP
    ]


async def _body(receive: Receive) -> AsyncIterator[bytes]:
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return
        yield message.get("body", b"")
        if not message.get("more_body"):
            return
