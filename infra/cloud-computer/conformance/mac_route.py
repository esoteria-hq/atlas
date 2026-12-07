"""Proves the Mac route end to end on a provisioned cloud computer, behind its real firewall
(docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).

/opt/cloud-computer/current/.venv/bin/python mac_route.py --key <the profile's key>
"""

import argparse
import asyncio
import http.server
import ipaddress
import re
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Coroutine, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cloud_computer.public_address import is_public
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
from run import ask, wait_for_service
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

# Public-looking: 11.0.0.0/8 is globally routed.
SITE = "11.0.0.80"
STAND_IN_MAC = "11.0.0.81"
PRIVATE_SITE = "10.253.68.1"
ASKER: dict[str, object] = {
    "session_id": "mac-route",
    "task_id": f"mac-route-{secrets.token_hex(4)}",
    "trigger": "chat",
}
WEB_PORTS = frozenset({80, 443})


@dataclass
class _Carried:
    writer: asyncio.StreamWriter
    may_send: int = INITIAL_CREDIT
    credited: asyncio.Event = field(default_factory=asyncio.Event)
    to_site: asyncio.Queue[bytes | None] = field(
        default_factory=lambda: asyncio.Queue[bytes | None]()
    )


class StandInMac:
    def __init__(self, key: str, source: str) -> None:
        self.refused: list[tuple[str, int]] = []
        self._key = key
        self._source = source
        self._streams: dict[int, _Carried] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._loop = asyncio.new_event_loop()
        self._looping = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._line: ClientConnection | None = None

    def attach(self) -> None:
        self._looping.start()
        self._call(self._attach())

    def drop(self) -> None:
        self._call(self._drop())
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._looping.join(10)

    def _call(self, work: Coroutine[Any, Any, None]) -> None:
        asyncio.run_coroutine_threadsafe(work, self._loop).result(30)

    async def _attach(self) -> None:
        self._line = await connect(
            "ws://127.0.0.1:8790/tunnel",
            additional_headers={"Authorization": f"Bearer {self._key}"},
        )
        self._spawn(self._read(self._line))

    async def _drop(self) -> None:
        if self._line is not None:
            await self._line.close()
        for carried in self._streams.values():
            carried.writer.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _spawn(self, work: Coroutine[Any, Any, None]) -> None:
        task = self._loop.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _send(self, frame: Frame) -> None:
        if self._line is not None:
            with suppress(ConnectionClosed):
                await self._line.send(encode(frame))

    async def _read(self, line: ClientConnection) -> None:
        with suppress(ConnectionClosed):
            async for message in line:
                assert isinstance(message, bytes), "the cloud computer sent a text message"
                await self._received(decode(message))

    async def _received(self, frame: Frame) -> None:
        match frame:
            case Open(stream, host, port):
                self._spawn(self._open(stream, host, port))
            case Data(stream, data) if stream in self._streams:
                self._streams[stream].to_site.put_nowait(data)
            case Close(stream) if stream in self._streams:
                self._streams[stream].to_site.put_nowait(None)
            case Credit(stream, granted) if stream in self._streams:
                self._streams[stream].may_send += granted
                self._streams[stream].credited.set()
            case Error(stream) if stream in self._streams:
                self._streams.pop(stream).writer.close()
            case Ping(nonce):
                await self._send(Pong(nonce))
            case _:
                pass

    async def _open(self, stream: int, host: str, port: int) -> None:
        if port not in WEB_PORTS:
            return await self._refuse(stream, "refused_port")
        try:
            answers = await asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM
            )
        except OSError:
            return await self._refuse(stream, "resolve_failed")
        addresses = list(dict.fromkeys(str(answer[4][0]) for answer in answers))
        if not all(is_public(ipaddress.ip_address(address)) for address in addresses):
            self.refused.append((host, port))
            return await self._refuse(stream, "refused_address")
        try:
            reader, writer = await asyncio.open_connection(
                addresses[0], port, local_addr=(self._source, 0)
            )
        except OSError:
            return await self._refuse(stream, "connect_failed")
        carried = self._streams[stream] = _Carried(writer)
        await self._send(Opened(stream))
        self._spawn(self._to_site(stream, carried))
        self._spawn(self._to_cloud(stream, reader, carried))

    async def _refuse(self, stream: int, reason: Reason) -> None:
        await self._send(Error(stream, reason))

    async def _to_site(self, stream: int, carried: _Carried) -> None:
        try:
            while (data := await carried.to_site.get()) is not None:
                carried.writer.write(data)
                await carried.writer.drain()
                await self._send(Credit(stream, len(data)))
            carried.writer.write_eof()
        except OSError:
            await self._send(Error(stream, "connection_lost"))

    async def _to_cloud(self, stream: int, reader: asyncio.StreamReader, carried: _Carried) -> None:
        try:
            while data := await reader.read(MAX_DATA):
                while data:
                    while carried.may_send == 0:
                        carried.credited.clear()
                        await carried.credited.wait()
                    piece, data = data[: carried.may_send], data[carried.may_send :]
                    carried.may_send -= len(piece)
                    await self._send(Data(stream, piece))
        except OSError:
            await self._send(Error(stream, "connection_lost"))
            return
        await self._send(Close(stream))


class _AddressEcho(http.server.BaseHTTPRequestHandler):
    answered = 0

    def do_GET(self) -> None:
        type(self).answered += 1
        body = f"<title>Address echo</title><p>Seen from {self.client_address[0]}</p>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def loopback_address(address: str) -> Generator[None]:
    subprocess.run(["ip", "address", "add", address + "/32", "dev", "lo"], check=True)
    try:
        yield
    finally:
        subprocess.run(["ip", "address", "del", address + "/32", "dev", "lo"], check=True)


@contextmanager
def site_on(address: str) -> Generator[type[_AddressEcho]]:
    handler = type("Echo", (_AddressEcho,), {"answered": 0})
    with loopback_address(address):
        server = http.server.ThreadingHTTPServer((address, 80), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield handler
        finally:
            server.shutdown()
            server.server_close()


def seen_from(key: str) -> str:
    url = f"http://{SITE}/address?at={time.time_ns()}"
    page = ask("/browser/navigate", {"url": url, **ASKER}, key, expect=200)[1]
    found = re.search(r"Seen from (\S+)", str(page["snapshot"]))
    assert found, page
    return found.group(1)


def route_becomes(key: str, route: str) -> None:
    deadline = time.monotonic() + 20
    while ask("/browsing-route", None, key)[1].get("route") != route:
        assert time.monotonic() < deadline, f"the browsing route never became {route}"
        time.sleep(0.2)


def verify(key: str) -> None:
    Path("/data/task-leases/ceiling-month").unlink(missing_ok=True)
    with site_on(SITE), loopback_address(STAND_IN_MAC), site_on(PRIVATE_SITE) as private:
        route_becomes(key, "cloud")
        assert seen_from(key) == SITE, "routing off, the site didn't see the direct path"
        print("ok    routing off, the site sees the cloud computer's own address")

        mac = StandInMac(key, STAND_IN_MAC)
        mac.attach()
        try:
            route_becomes(key, "mac")
            assert seen_from(key) == STAND_IN_MAC, "the site didn't see the stand-in Mac"
            print("ok    a Mac attached, the site sees the Mac's address")

            url = f"http://{PRIVATE_SITE}/"
            refused = ask("/browser/navigate", {"url": url, **ASKER}, key, expect=502)[1]
            assert refused == {"error": f"Couldn't open {url}: net::ERR_CONNECTION_REFUSED"}, (
                refused
            )
            assert (PRIVATE_SITE, 80) in mac.refused, "the private site never reached the Mac"
            assert private.answered == 0, "the private site was reached"
            print("ok    a private address through the Mac is refused, and the page fails")
        finally:
            mac.drop()

        route_becomes(key, "cloud")
        assert seen_from(key) == SITE, "the Mac gone, the site didn't see the direct path again"
        print("ok    the Mac gone, the next page comes from the cloud computer's own address")
    ask("/browser/release", ASKER, key)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key", required=True, help="the key the user's profile sends")
    key = parser.parse_args().key
    wait_for_service(key)
    verify(key)


if __name__ == "__main__":
    main()
