"""The fake cloud computer's Screen (`fake.screen`, `tests.fakes.fake_cloud_computer`): a ticket,
what it shows each viewer, and what viewers sent it."""

import asyncio
import threading
import time

from atlas.integrations.cloud_computer import ScreenClosed, ScreenLink
from tests.waits import HANG_GUARD


class FakeScreen:
    """The cloud computer's Screen: a ticket for it, what it shows each viewer (`shows`), and
    what viewers sent it (`received`, `wait_for`); safe to drive from the test's thread."""

    def __init__(self) -> None:
        self.ticket = "screen-ticket-1"
        self.opened_with: list[str] = []
        self._shown: list[bytes] = []
        self._received = bytearray()
        self._lock = threading.Lock()

    def shows(self, data: bytes) -> None:
        self._shown.append(data)

    def wait_for(self, data: bytes) -> None:
        deadline = time.monotonic() + HANG_GUARD
        while time.monotonic() < deadline:
            with self._lock:
                if data in self._received:
                    return
            time.sleep(0.01)
        raise AssertionError(f"the screen never got {data!r}")

    async def open(self, ticket: str) -> ScreenLink:
        self.opened_with.append(ticket)
        link = _FakeScreenLink(self)
        for data in self._shown:
            link.queue.put_nowait(data)
        return link

    def got(self, data: bytes) -> None:
        with self._lock:
            self._received += data


class _FakeScreenLink:
    def __init__(self, screen: FakeScreen) -> None:
        self._screen = screen
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    async def send(self, data: bytes) -> None:
        self._screen.got(data)

    async def receive(self) -> bytes:
        data = await self.queue.get()
        if data is None:
            raise ScreenClosed
        return data

    async def close(self) -> None:
        self.queue.put_nowait(None)
