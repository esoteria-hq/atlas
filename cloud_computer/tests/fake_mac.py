"""A stand-in for a Mac carrying its cloud computer's browsing. It attaches at `/tunnel` with the
key, as the engine's relay does for a Mac, and opens each stream it is asked for as a real socket
to that host and port, honouring credit both ways as the Mac's traffic line must. `addresses`
holds the local address of every socket it opened: the address a site sees when a page comes
over the Mac route, and never one the Cloud route's sockets have."""

import asyncio
import threading
from collections.abc import Coroutine
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Self

import anyio
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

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
    encode,
)
from tests.conftest import KEY

KEY_HEADER = {"Authorization": f"Bearer {KEY}"}


@dataclass
class _Carried:
    writer: asyncio.StreamWriter
    # Bytes the cloud computer may still send before this end grants more.
    window: int = INITIAL_CREDIT
    # Bytes this end may still send before the cloud computer grants more.
    credit: int = INITIAL_CREDIT
    credited: asyncio.Event = field(default_factory=asyncio.Event)
    # The cloud computer's bytes for the site, in order; None once it has closed its side.
    to_site: asyncio.Queue[bytes | None] = field(
        default_factory=lambda: asyncio.Queue[bytes | None]()
    )


class FakeMac:
    def __init__(
        self, service: TestClient, *, silent: bool = False, refuse: Reason | None = None
    ) -> None:
        """A stand-in that opens each stream for real, unless `silent` (it never answers an
        open) or told to `refuse` every open with that reason."""
        self.addresses: set[str] = set()
        self.opened: list[tuple[str, int]] = []
        self.pongs: list[int] = []
        # The cloud computer sent past the credit this end granted.
        self.overrun = False
        # How the cloud computer closed the line, if it did.
        self.closed: WebSocketDisconnect | None = None
        self._service = service
        self._silent = silent
        self._refuse: Reason | None = refuse
        self._streams: dict[int, _Carried] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._dropped = False
        self._loop = asyncio.new_event_loop()
        self._looping = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._reading = threading.Thread(target=self._read, daemon=True)

    def attach(self) -> Self:
        self._session = self._service.websocket_connect("/tunnel", headers=KEY_HEADER)
        self._line = self._session.__enter__()
        self._looping.start()
        self._reading.start()
        return self

    def drop(self) -> None:
        """The line goes, as when the Mac sleeps or Atlas quits: every socket it opened closes."""
        self._dropped = True
        self._session.__exit__(None, None, None)
        self._reading.join(5)

        asyncio.run_coroutine_threadsafe(self._stop(), self._loop).result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._looping.join(5)

    async def _stop(self) -> None:
        for carried in self._streams.values():
            carried.writer.close()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def ping(self, nonce: int) -> None:
        self._send(Ping(nonce))

    def __enter__(self) -> Self:
        return self.attach()

    def __exit__(self, *_: object) -> None:
        if not self._dropped:
            self.drop()

    def _read(self) -> None:
        try:
            while True:
                frame = decode(self._line.receive_bytes())
                self._loop.call_soon_threadsafe(self._received, frame)
        except WebSocketDisconnect as closed:
            self.closed = closed
        except (anyio.EndOfStream, anyio.ClosedResourceError, anyio.BrokenResourceError):
            pass

    def _send(self, frame: Frame) -> None:
        if self._dropped:
            return
        with suppress(anyio.ClosedResourceError, anyio.BrokenResourceError, RuntimeError):
            self._line.send_bytes(encode(frame))

    def _spawn(self, work: Coroutine[Any, Any, None]) -> None:
        task = self._loop.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _received(self, frame: Frame) -> None:
        match frame:
            case Open(stream, host, port):
                self.opened.append((host, port))
                self._spawn(self._open(stream, host, port))
            case Data(stream, data) if stream in self._streams:
                carried = self._streams[stream]
                self.overrun |= len(data) > carried.window
                carried.window -= len(data)
                carried.to_site.put_nowait(data)
            case Close(stream) if stream in self._streams:
                self._streams[stream].to_site.put_nowait(None)
            case Credit(stream, granted) if stream in self._streams:
                self._streams[stream].credit += granted
                self._streams[stream].credited.set()
            case Error(stream) if stream in self._streams:
                self._streams.pop(stream).writer.close()
            case Ping(nonce):
                self._send(Pong(nonce))
            case Pong(nonce):
                self.pongs.append(nonce)
            case _:
                pass

    async def _open(self, stream: int, host: str, port: int) -> None:
        if self._silent:
            return
        if self._refuse is not None:
            self._send(Error(stream, self._refuse))
            return
        try:
            reader, writer = await asyncio.open_connection(host, port)
        except OSError:
            self._send(Error(stream, "connect_failed"))
            return
        address, local_port = writer.get_extra_info("sockname")[:2]
        self.addresses.add(f"{address}:{local_port}")
        carried = self._streams[stream] = _Carried(writer)
        self._send(Opened(stream))
        self._spawn(self._to_site(stream, carried))
        self._spawn(self._to_cloud(stream, reader, carried))

    async def _to_site(self, stream: int, carried: _Carried) -> None:
        try:
            while (data := await carried.to_site.get()) is not None:
                carried.writer.write(data)
                await carried.writer.drain()
                carried.window += len(data)
                self._send(Credit(stream, len(data)))
            carried.writer.write_eof()
        except OSError:
            self._send(Error(stream, "connection_lost"))

    async def _to_cloud(self, stream: int, reader: asyncio.StreamReader, carried: _Carried) -> None:
        try:
            while data := await reader.read(MAX_DATA):
                while data:
                    while carried.credit == 0:
                        carried.credited.clear()
                        await carried.credited.wait()
                    piece, data = data[: carried.credit], data[carried.credit :]
                    carried.credit -= len(piece)
                    self._send(Data(stream, piece))
        except OSError:
            self._send(Error(stream, "connection_lost"))
            return
        self._send(Close(stream))
