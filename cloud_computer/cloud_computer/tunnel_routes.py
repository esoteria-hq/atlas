"""The Mac route's tunnel endpoint, which the engine's relay attaches for a Mac, and the read of
which route the browser is using.

One tunnel at a time: a new attach replaces the one before, closed with the reason, so the Mac
that connected last carries the browsing. While a tunnel is attached the proxy uses the Mac route;
when it goes, the Cloud route again. Either change closes every open connection
(docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).
"""

from contextlib import suppress

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from cloud_computer import keys
from cloud_computer.browser_proxy import BrowserProxy
from cloud_computer.contracts import RouteState
from cloud_computer.mac_route import TUNNEL_ENDED, MacRoute, Send
from cloud_computer.tunnel_frames import FrameRefused

# WebSocket close codes and reasons; why a whole tunnel ends is its close reason, not a frame.
REFUSED = 4403
REPLACED = 4409
REPLACED_REASON = "Another Mac's tunnel replaced this one."
NOT_A_FRAME = 1002


class _Attached:
    def __init__(self) -> None:
        self.line: WebSocket | None = None
        self.route: MacRoute | None = None


def add_tunnel_routes(app: FastAPI, proxy: BrowserProxy, key_hash: str) -> None:
    attached = _Attached()

    @app.websocket("/tunnel")
    async def tunnel(line: WebSocket) -> None:
        """A Mac's tunnel, for a caller with the cloud computer's key (WebSockets pass by the
        HTTP guard, so it is checked here, as the Screen checks it)."""
        if not keys.matches(line.headers.get("authorization"), key_hash):
            await line.close(code=REFUSED)
            return
        await line.accept()
        route = MacRoute(_sender(line))
        replaced, attached.line = attached.line, line
        if attached.route is not None:
            attached.route.end()
        attached.route = route
        try:
            # `use` takes the route before it first waits, so a later attach always wins.
            await proxy.use(route)
            if replaced is not None:
                with suppress(RuntimeError, OSError, WebSocketDisconnect):
                    await replaced.close(code=REPLACED, reason=REPLACED_REASON)
            await _carry(line, route)
        finally:
            route.end()
            if attached.route is route:
                attached.line = attached.route = None
                await proxy.use(proxy.cloud)

    @app.get("/browsing-route")
    def browsing_route() -> RouteState:
        """For the engine: whether the browser reaches sites from a Mac or from the cloud."""
        return RouteState(route=proxy.route.name)


async def _carry(line: WebSocket, route: MacRoute) -> None:
    """Hands each frame from the Mac to the route until the line or the tunnel ends."""
    while True:
        message = await line.receive()
        if message["type"] == "websocket.disconnect":
            return
        raw = message.get("bytes")
        try:
            if raw is None:
                raise FrameRefused("tunnel frames are binary messages")
            await route.received(raw)
        except FrameRefused as refused:
            with suppress(RuntimeError, OSError, WebSocketDisconnect):
                await line.close(code=NOT_A_FRAME, reason=f"Not a tunnel frame: {refused}.")
            return
        except ConnectionResetError:
            return


def _sender(line: WebSocket) -> Send:
    async def send(raw: bytes) -> None:
        try:
            await line.send_bytes(raw)
        except (RuntimeError, OSError, WebSocketDisconnect) as gone:
            raise ConnectionResetError(TUNNEL_ENDED) from gone

    return send
