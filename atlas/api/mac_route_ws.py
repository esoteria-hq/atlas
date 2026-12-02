"""WS /mac-route: a Mac's traffic line, joined to the cloud computer's tunnel endpoint so its
browsing reaches sites through that Mac
(docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).

The relay passes each message whole, both ways, and never reads one. It attaches the tunnel when
the Mac's line opens, again whenever the cloud computer is woken for work, and every
`retry_every` seconds; it never wakes the machine for the route alone. Every `ping_every` it
writes a `ping` frame of its own to each end, which keeps a quiet route through Caddy's
300-second idle timeout; an end that sends nothing within `answer_within` is gone, and the route
ends as if it had closed. Each end's `pong` is passed on unread like any message, and the other
end ignores it. One Mac at a time: a newer line replaces the one before, which is closed with
REPLACED; that Mac dials again with `?resume=1`, which is refused (closed before it opens) while
another Mac's line is open. The tunnel and the line end together: the cloud computer's end
closing closes the Mac's line with TUNNEL_ENDED (every stream on it is gone, so the Mac dials
again for a fresh one), and the line closing detaches the tunnel, so browsing falls back to the
Cloud route. Whoever the relay is given hears each change of route: `mac` once a tunnel is
attached, `cloud` once it goes.
"""

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import count

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from atlas.api.auth import accept_with_bearer
from atlas.integrations.cloud_computer_tunnel import (
    TunnelClosed,
    TunnelLink,
    TunnelOpener,
    TunnelUnavailable,
)
from atlas.integrations.cloud_computer_types import BrowsingRoute

logger = logging.getLogger(__name__)

# WebSocket close codes the Mac hears, with their reasons.
REPLACED = 4409
TUNNEL_ENDED = 4410
MAC_SILENT = 4408
_NOT_BINARY = 1003

# The one frame the relay writes (ADR's table: type 7 on stream 0, then a four-byte nonce).
_PING = b"\x07\x00\x00\x00\x00"


def ping_frame(nonce: int) -> bytes:
    """The relay's `ping` frame carrying `nonce` (wrapped to four bytes), as the cloud computer's
    tunnel_frames.py encodes it."""
    return _PING + (nonce % 2**32).to_bytes(4, "big")


type _Ending = tuple[int, str] | None
"""How the Mac's line is closed, or None when the Mac closed it."""


@dataclass(frozen=True)
class MacRouteTiming:
    """`retry_every`: how often a waiting Mac tries the cloud computer again. `ping_every`: how
    often each end is pinged, well inside Caddy's 300-second idle timeout. `answer_within`: how
    long an end may stay silent after a ping, generous beside an Ohio-India round trip."""

    retry_every: float = 60.0
    ping_every: float = 60.0
    answer_within: float = 30.0


@dataclass
class _MacLine:
    socket: WebSocket
    tunnel: TunnelLink | None = None
    replaced: asyncio.Event = field(default_factory=asyncio.Event)
    heard_mac: asyncio.Event = field(default_factory=asyncio.Event)
    heard_cloud: asyncio.Event = field(default_factory=asyncio.Event)
    # The relay's pings and the tunnel's messages both go to the Mac.
    sending: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def to_mac(self, data: bytes) -> bool:
        """Whether `data` reached the Mac's socket."""
        try:
            async with self.sending:
                await self.socket.send_bytes(data)
        except (RuntimeError, OSError, WebSocketDisconnect):
            return False
        return True


def _nobody(route: BrowsingRoute) -> None:
    pass


class MacRouteRelay:
    """Joins the newest Mac's traffic line to the tunnel `open_tunnel` attaches (none without a
    cloud computer: the line is held, and nothing is attached), telling `rerouted` each change of
    the route the cloud computer's browser reaches sites by."""

    def __init__(
        self,
        open_tunnel: TunnelOpener | None,
        timing: MacRouteTiming | None = None,
        rerouted: Callable[[BrowsingRoute], None] = _nobody,
    ) -> None:
        self._open_tunnel = open_tunnel
        self._timing = timing or MacRouteTiming()
        self._rerouted = rerouted
        self._line: _MacLine | None = None
        self._woken = asyncio.Event()

    @property
    def carrying(self) -> bool:
        """Whether a Mac's traffic line is open now, attached to the cloud computer or waiting."""
        return self._line is not None

    def _route(self) -> BrowsingRoute:
        return "mac" if self._line is not None and self._line.tunnel is not None else "cloud"

    def woken(self) -> None:
        """The cloud computer is awake for work: a Mac waiting on its route attaches now."""
        self._woken.set()

    async def carry(self, socket: WebSocket) -> None:
        """Carries the accepted `socket` until it, its tunnel or a newer Mac's line ends it."""
        line = _MacLine(socket)
        before, self._line = self._line, line
        if before is not None:
            before.replaced.set()
        tasks = [
            asyncio.create_task(self._from_mac(line)),
            asyncio.create_task(self._to_mac(line)),
            asyncio.create_task(_replaced(line)),
            asyncio.create_task(self._ping(line)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            ending = next(iter(done)).result()
        finally:
            if self._line is line:
                self._line = None
            for task in tasks:
                task.cancel()
            # Waited for, not gathered, so that a cancelled server's cancellation stays its own.
            await asyncio.wait(tasks)
        if ending is not None:
            await _close(socket, *ending)

    async def _from_mac(self, line: _MacLine) -> _Ending:
        while True:
            message = await line.socket.receive()
            if message["type"] == "websocket.disconnect":
                return None
            line.heard_mac.set()
            data = message.get("bytes")
            if data is None:
                return _NOT_BINARY, "The Mac route carries binary messages only."
            if line.tunnel is not None:
                # A closed tunnel is _to_mac's to hear.
                with suppress(TunnelClosed):
                    await line.tunnel.send(data)

    async def _to_mac(self, line: _MacLine) -> _Ending:
        tunnel = line.tunnel = await self._attach()
        self._rerouted(self._route())
        try:
            while True:
                try:
                    data = await tunnel.receive()
                except TunnelClosed:
                    return TUNNEL_ENDED, "The cloud computer's end of the route closed."
                line.heard_cloud.set()
                if not await line.to_mac(data):
                    return None
        finally:
            # Detached, so the cloud computer falls back to the Cloud route at once.
            line.tunnel = None
            self._rerouted(self._route())
            await tunnel.close()

    async def _attach(self) -> TunnelLink:
        while True:
            if self._open_tunnel is not None:
                self._woken.clear()
                try:
                    return await self._open_tunnel()
                except TunnelUnavailable as why:
                    logger.info("the Mac route waits for the cloud computer: %s", why)
            with suppress(TimeoutError):
                await asyncio.wait_for(self._woken.wait(), self._timing.retry_every)

    async def _ping(self, line: _MacLine) -> _Ending:
        """Pings both ends each round; returns once one of them stays silent past its bound."""
        for nonce in count():
            await asyncio.sleep(self._timing.ping_every)  # noqa: TID251 - pings the socket to keep it open
            ping = ping_frame(nonce)
            tunnel = line.tunnel
            line.heard_mac.clear()
            line.heard_cloud.clear()
            if not await line.to_mac(ping):
                return None
            awaited = [line.heard_mac]
            if tunnel is not None:
                awaited.append(line.heard_cloud)
                with suppress(TunnelClosed):  # _to_mac hears a closed tunnel
                    await tunnel.send(ping)
            with suppress(TimeoutError):
                await asyncio.wait_for(
                    asyncio.gather(*(heard.wait() for heard in awaited)),
                    self._timing.answer_within,
                )
            if not line.heard_mac.is_set():
                return MAC_SILENT, "The Mac stopped answering the route's pings."
            if tunnel is not None and not line.heard_cloud.is_set():
                return TUNNEL_ENDED, "The cloud computer stopped answering the route's pings."


async def _replaced(line: _MacLine) -> _Ending:
    await line.replaced.wait()
    return REPLACED, "Another Mac's route replaced this one."


async def _close(socket: WebSocket, code: int, reason: str) -> None:
    if WebSocketState.DISCONNECTED not in (socket.client_state, socket.application_state):
        with suppress(RuntimeError, OSError):
            await socket.close(code, reason)


def add_mac_route(app: FastAPI, relay: MacRouteRelay) -> None:
    """WS /mac-route, opened by the desktop's main process with the profile's token."""

    @app.websocket("/mac-route")
    async def mac_route(socket: WebSocket) -> None:
        if socket.query_params.get("resume") == "1" and relay.carrying:
            # A Mac a newer one replaced takes the route back only once no Mac carries it, so
            # two Macs never take it from each other in turn.
            await socket.close(code=REPLACED)
            return
        await accept_with_bearer(socket)
        await relay.carry(socket)
