"""Scripted fake of the cloud computer's tunnel endpoint (`/tunnel`), as the engine's relay
attaches a Mac's route to it; safe to drive from the test's thread.

    endpoint.asleep = True        # attaching fails as it does while the machine sleeps
    endpoint.wait_until_tried()   # the relay tried to attach (and, asleep, couldn't)
    endpoint.wait_until_attached()
    endpoint.sends(b"...")        # bytes the cloud computer sends down the tunnel
    endpoint.wait_for(b"...")     # bytes the Mac sent up it reached the cloud computer
    endpoint.ends()               # the cloud computer's end closes
    endpoint.silent = True        # it stops answering pings, as a hung machine does

It answers each `ping` frame with its `pong`, as the cloud computer service does.
"""

import asyncio
import threading
import time
from collections.abc import Callable

from atlas.integrations.cloud_computer_tunnel import TunnelClosed, TunnelLink, TunnelUnavailable
from tests.waits import HANG_GUARD

# A ping frame's head (type 7, stream 0) before its four-byte nonce, and a pong's.
PING = b"\x07\x00\x00\x00\x00"
PONG = b"\x08\x00\x00\x00\x00"


class FakeTunnelEndpoint:
    def __init__(self) -> None:
        self.asleep = False
        self.silent = False
        self.tries = 0
        self.received: list[bytes] = []
        self._links: list[_FakeTunnelLink] = []
        self._lock = threading.Lock()

    async def open(self) -> TunnelLink:
        with self._lock:
            self.tries += 1
            if self.asleep:
                raise TunnelUnavailable("The cloud computer isn't answering.")
            link = _FakeTunnelLink(self, asyncio.get_running_loop())
            self._links.append(link)
        return link

    @property
    def attached(self) -> bool:
        with self._lock:
            return any(not link.closed for link in self._links)

    @property
    def attaches(self) -> int:
        with self._lock:
            return len(self._links)

    def wait_until_tried(self, times: int = 1) -> None:
        _wait(lambda: self.tries >= times, f"the relay never tried to attach {times} times")

    def wait_until_attached(self) -> None:
        _wait(lambda: self.attached, "the relay never attached a tunnel")

    def wait_until_detached(self) -> None:
        _wait(lambda: not self.attached, "the tunnel was never closed")

    def sends(self, data: bytes) -> None:
        self._current().put(data)

    def ends(self) -> None:
        self._current().put(None)

    def wait_for(self, data: bytes) -> None:
        def arrived() -> bool:
            with self._lock:
                return data in self.received

        _wait(arrived, f"the cloud computer never got {data!r}")

    @property
    def pings(self) -> int:
        with self._lock:
            return sum(data.startswith(PING) for data in self.received)

    def got(self, data: bytes) -> bytes | None:
        """Records `data`; the pong that answers it, if it is a ping."""
        with self._lock:
            self.received.append(data)
            if data.startswith(PING) and len(data) == len(PING) + 4 and not self.silent:
                return PONG + data[len(PING) :]
            return None

    def _current(self) -> "_FakeTunnelLink":
        with self._lock:
            return next(link for link in reversed(self._links) if not link.closed)


class _FakeTunnelLink:
    def __init__(self, endpoint: FakeTunnelEndpoint, loop: asyncio.AbstractEventLoop) -> None:
        self._endpoint = endpoint
        self._loop = loop
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.closed = False

    def put(self, data: bytes | None) -> None:
        self._loop.call_soon_threadsafe(self._queue.put_nowait, data)

    async def send(self, data: bytes) -> None:
        if self.closed:
            raise TunnelClosed
        answer = self._endpoint.got(data)
        if answer is not None:
            self._queue.put_nowait(answer)

    async def receive(self) -> bytes:
        data = await self._queue.get()
        if data is None:
            self.closed = True
            raise TunnelClosed
        return data

    async def close(self) -> None:
        self.closed = True
        self._queue.put_nowait(None)


def _wait(done: Callable[[], bool], failure: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if done():
            return
        time.sleep(0.01)
    raise AssertionError(failure)
