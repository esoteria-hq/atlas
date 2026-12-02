"""The Mac route: the proxy's connections carried as streams over the one tunnel a Mac attached.

Each connection Chrome makes is a stream with its own id, opened, carried and closed by the
frames in tunnel_frames.py, as docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md
lays them out. Each direction of a stream sends only as much `data` as the other end has granted,
so nothing here buffers more of a stream than the credit it gave. When the tunnel ends, every
stream on it fails at once, and so does every later open.
"""

import asyncio
import socket
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress

from cloud_computer.browser_proxy import Refused, Upstream
from cloud_computer.contracts import BrowsingRoute
from cloud_computer.tunnel_frames import (
    INITIAL_CREDIT,
    MAX_DATA,
    Close,
    Credit,
    Data,
    Error,
    Frame,
    Open,
    Opened,
    Ping,
    Pong,
    Reason,
    decode,
)
from cloud_computer.tunnel_frames import encode as _encode

Send = Callable[[bytes], Awaitable[None]]
"""Sends one frame's bytes down the tunnel; ConnectionResetError once the tunnel is gone."""

TUNNEL_ENDED = "The Mac's tunnel closed."


class MacRoute:
    """The route over one attached tunnel, whose frames go out by `send` and come in by
    `received`; `end` once the tunnel is gone."""

    name: BrowsingRoute = "mac"

    def __init__(self, send: Send) -> None:
        self._send_bytes = send
        self._sending = asyncio.Lock()
        self._streams: dict[int, _Stream] = {}
        self._next = 1
        self._ended = False
        self._abandoning: set[asyncio.Task[None]] = set()

    async def open(self, host: str, port: int) -> Upstream:
        """A stream to `host` on `port` once the Mac answers `opened`; Refused, or an OSError
        naming what went wrong, when it answers `error` or the tunnel ends first."""
        if self._ended:
            raise ConnectionResetError(TUNNEL_ENDED)
        stream = _Stream(self, self._next)
        self._next += 1
        self._streams[stream.id] = stream
        try:
            await self.send(Open(stream.id, host, port))
            await stream.opened
        except BaseException:
            # Given up on (the proxy's deadline, or Chrome went away): the Mac drops it too.
            if stream.id in self._streams:
                self._abandon(stream)
            raise
        return stream

    async def received(self, raw: bytes) -> None:
        """Acts on one frame from the Mac. FrameRefused when `raw` isn't a frame at all, which
        ends the tunnel; a frame that doesn't fit its stream ends only that stream."""
        frame = decode(raw)
        match frame:
            case Ping(nonce):
                await self.send(Pong(nonce))
            case Pong():
                pass
            case _:
                stream = self._streams.get(frame.stream)
                if stream is None:
                    if frame.stream >= self._next:
                        await self.send(Error(frame.stream, "protocol_error"))
                    # Otherwise it was sent before the Mac heard this end finish the stream.
                    return
                if (reason := stream.heard(frame)) is not None:
                    self.forget(stream, ConnectionResetError(f"The Mac's stream broke: {reason}."))
                    await self.send(Error(stream.id, reason))

    def end(self) -> None:
        """The tunnel is gone: every stream fails now, and every later open at once."""
        self._ended = True
        for stream in list(self._streams.values()):
            self.forget(stream, ConnectionResetError(TUNNEL_ENDED))

    async def send(self, frame: Frame) -> None:
        if self._ended:
            raise ConnectionResetError(TUNNEL_ENDED)
        async with self._sending:
            await self._send_bytes(_encode(frame))

    def forget(self, stream: "_Stream", failure: Exception | None = None) -> None:
        """`stream` is over; with `failure`, whatever waits on it fails with that."""
        self._streams.pop(stream.id, None)
        if failure is not None:
            stream.fail(failure)

    def _abandon(self, stream: "_Stream") -> None:
        # Nothing waits on the open any longer, so nothing should hear how it ended.
        stream.opened.cancel()
        self.forget(stream, ConnectionResetError("The connection was given up on."))
        task = asyncio.get_running_loop().create_task(self.lost(stream.id))
        self._abandoning.add(task)
        task.add_done_callback(self._abandoning.discard)

    async def lost(self, stream: int) -> None:
        """Tells the Mac this end broke `stream`, if the tunnel is still there to hear it."""
        with suppress(ConnectionResetError):
            await self.send(Error(stream, "connection_lost"))


class _Stream:
    """One connection over the tunnel, as the proxy's Upstream."""

    def __init__(self, route: MacRoute, stream: int) -> None:
        self.id = stream
        self.opened: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._route = route
        self._inbound: deque[bytes] = deque()
        self._arrived = asyncio.Event()
        self._credited = asyncio.Event()
        # What the Mac may still send before this end grants more, and what it has consumed
        # since this end last granted.
        self._window = INITIAL_CREDIT
        self._consumed = 0
        # What this end may still send before the Mac grants more.
        self._credit = INITIAL_CREDIT
        self._their_close = False
        self._our_close = False
        self._failure: Exception | None = None

    def heard(self, frame: Frame) -> Reason | None:
        """Takes in a frame from the Mac on this stream; the reason to end the stream when the
        frame doesn't fit it."""
        match frame:
            case Opened() if not self.opened.done():
                self.opened.set_result(None)
            case Data(_, data) if self.opened.done() and not self._their_close:
                if len(data) > self._window:
                    return "credit_exceeded"
                self._window -= len(data)
                self._inbound.append(data)
                self._arrived.set()
            case Close() if self.opened.done() and not self._their_close:
                self._their_close = True
                self._arrived.set()
                if self._our_close:
                    self._route.forget(self)
            case Credit(_, granted):
                self._credit += granted
                self._credited.set()
            case Error(_, reason):
                self._route.forget(self, _failure(reason, before_opened=not self.opened.done()))
            case _:
                return "protocol_error"
        return None

    def fail(self, failure: Exception) -> None:
        if self._failure is None:
            self._failure = failure
        if not self.opened.done():
            self.opened.set_exception(failure)
        self._arrived.set()
        self._credited.set()

    async def read(self) -> bytes:
        if self._consumed and not self._their_close and self._failure is None:
            granted, self._consumed = self._consumed, 0
            self._window += granted
            await self._route.send(Credit(self.id, granted))
        while not self._inbound and not self._their_close and self._failure is None:
            self._arrived.clear()
            await self._arrived.wait()
        if self._failure is not None:
            raise self._failure
        if not self._inbound:
            return b""
        data = self._inbound.popleft()
        self._consumed += len(data)
        return data

    async def write(self, data: bytes) -> None:
        left = memoryview(data)
        while left:
            while self._credit == 0 and self._failure is None:
                self._credited.clear()
                await self._credited.wait()
            if self._failure is not None:
                raise self._failure
            piece = bytes(left[: min(self._credit, MAX_DATA)])
            self._credit -= len(piece)
            await self._route.send(Data(self.id, piece))
            left = left[len(piece) :]

    async def write_eof(self) -> None:
        if self._our_close or self._failure is not None:
            return
        self._our_close = True
        await self._route.send(Close(self.id))
        if self._their_close:
            self._route.forget(self)

    async def close(self) -> None:
        """Ends the stream; unless both ends had closed it, the Mac is told it broke."""
        finished = self._our_close and self._their_close
        if finished or self._failure is not None:
            return
        self._route.forget(self, ConnectionResetError("The connection was closed."))
        await self._route.lost(self.id)


def _failure(reason: Reason, *, before_opened: bool) -> Exception:
    """What the Mac's `reason` reads as to the proxy, which tells Chrome as it would have heard
    reaching the site itself: refusals as a refused connection, a name as a name not resolved."""
    if not before_opened:
        return ConnectionResetError(f"The Mac's connection to the site broke: {reason}.")
    match reason:
        case "refused_port" | "refused_address":
            return Refused(f"The Mac won't carry that connection: {reason}.")
        case "resolve_failed":
            return socket.gaierror(socket.EAI_NONAME, "The Mac couldn't resolve the site's name.")
        case _:
            return OSError(f"The Mac couldn't open the site: {reason}.")
