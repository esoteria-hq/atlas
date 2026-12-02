"""The one proxy every Chrome on this cloud computer browses through, listening on loopback.

HTTPS arrives as CONNECT and plain HTTP as a request for an absolute address. Each connection
goes out by the route in use: the Cloud route by default, which carries any port as Chrome did
before the proxy and runs as Chrome's own user, so the firewall's limits still hold, and which
refuses non-public addresses itself too; the Mac route carries ports 80 and 443 only. Changing
the route closes every open connection, so Chrome reconnects on the new one at once
(docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).
"""

import asyncio
import ipaddress
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.contracts import BrowsingRoute
from cloud_computer.public_address import IPAddress, is_public

WEB_PORTS = frozenset({80, 443})
_CHUNK = 64 * 1024
# A request's or response's head, which is all the proxy itself reads, is at most this long.
_HEAD_LIMIT = 64 * 1024
_HEAD_SECONDS = 10.0
_OPEN_SECONDS = 15.0
_CLOSE_SECONDS = 5.0
# What a tunnel frame can name (tunnel_frames.py): a DNS name or a bare IP literal.
_HOST = re.compile(r"[A-Za-z0-9._:-]{1,253}")
# Headers about one hop, never passed to the next: the proxy speaks for each side itself.
_HOP = frozenset(
    {b"connection", b"keep-alive", b"proxy-connection", b"proxy-authorization", b"te", b"upgrade"}
)
# A tunnel the proxy doesn't open is answered with one of these, which Chrome reports only as a
# failed tunnel. A plain HTTP request it doesn't carry gets no answer at all, so Chrome reports a
# network error as it did when the firewall refused one; a 403 page would read as the site's own.
_REFUSED = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_FAILED = b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_MALFORMED = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_TUNNELLED = b"HTTP/1.1 200 Connection Established\r\n\r\n"
# What Chrome reports when the proxy didn't open a site: it hears no more than that.
_MASKED = frozenset({"net::ERR_TUNNEL_CONNECTION_FAILED", "net::ERR_EMPTY_RESPONSE"})
# Why a site the Mac route didn't open in time failed: the Mac carrying it went quiet, which a
# bare ERR_CONNECTION_TIMED_OUT would blame on the site.
MAC_DIDNT_ANSWER = "the user's Mac, which carries this browsing, didn't answer; it may be asleep"
# Why the proxy last couldn't open a site, kept for this many sites.
_REMEMBERED = 64


class Refused(Exception):
    """The route won't carry a connection to that site, by its rules (not a failure)."""


class Upstream(Protocol):
    """One connection a route opened to a site."""

    async def read(self) -> bytes:
        """The site's next bytes; empty once it has sent all it will."""
        ...

    async def write(self, data: bytes) -> None:
        """Sends `data`, waiting while the way to the site is full."""
        ...

    async def write_eof(self) -> None:
        """Nothing more will be sent to the site; its bytes may still come."""
        ...

    async def close(self) -> None: ...


class Route(Protocol):
    """A way out to sites, chosen for each new connection."""

    @property
    def name(self) -> BrowsingRoute: ...

    async def open(self, host: str, port: int) -> Upstream:
        """A connection to `host` on `port`; Refused by the route's rules, OSError when the site
        can't be reached."""
        ...


class CloudRoute:
    """Straight out from the cloud computer, to exactly the addresses `host` resolved to, and
    only when every one of them `admits` (public, unless told otherwise)."""

    name: BrowsingRoute = "cloud"

    def __init__(self, *, admits: Callable[[IPAddress], bool] = is_public) -> None:
        self._admits = admits

    async def open(self, host: str, port: int) -> Upstream:
        answers = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = list(dict.fromkeys(str(answer[4][0]) for answer in answers))
        if not addresses or not all(self._admitted(address) for address in addresses):
            raise Refused(f"{host} isn't a public address.")
        return await _connect_addresses(addresses, port)

    def _admitted(self, address: str) -> bool:
        try:
            return self._admits(ipaddress.ip_address(address))
        except ValueError:
            return False


async def _connect_addresses(addresses: list[str], port: int) -> Upstream:
    """Race only prevalidated numeric addresses; close every losing or cancelled connection."""

    async def connect(
        address: str, delay: float
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        await asyncio.sleep(delay)
        return await asyncio.open_connection(address, port, limit=_CHUNK)

    attempts = [
        asyncio.create_task(connect(address, index * 0.25))
        for index, address in enumerate(addresses)
    ]
    selected: tuple[asyncio.StreamReader, asyncio.StreamWriter] | None = None
    failed: OSError = OSError("The site's addresses could not be reached.")
    try:
        for attempt in asyncio.as_completed(attempts):
            try:
                selected = await attempt
            except OSError as error:
                failed = error
                continue
            return _Socket(*selected)
        raise failed
    finally:

        async def cleanup() -> None:
            for attempt in attempts:
                if not attempt.done():
                    attempt.cancel()
            for outcome in await asyncio.gather(*attempts, return_exceptions=True):
                if isinstance(outcome, tuple) and outcome is not selected:
                    await _closed(outcome[1])

        try:
            await finish_cleanup(cleanup())
        except BaseException:
            if selected is not None:
                await finish_cleanup(_closed(selected[1]))
            raise


class _Socket:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader, self._writer = reader, writer

    async def read(self) -> bytes:
        return await self._reader.read(_CHUNK)

    async def write(self, data: bytes) -> None:
        self._writer.write(data)
        await self._writer.drain()

    async def write_eof(self) -> None:
        if self._writer.can_write_eof():
            self._writer.write_eof()

    async def close(self) -> None:
        await _closed(self._writer)


class BrowserProxy:
    """The proxy, carrying connections by `route` (the Cloud route unless given one) until told
    to `use` another. The Cloud route carries any port; the Mac route only `mac_ports`.

    Start it before any Chrome, which takes `chrome_flags()`; close it after the last.
    `carry_loopback` has Chrome send loopback addresses through it too, which only tests want:
    on the cloud computer loopback is the service itself and pages the terminal serves.
    """

    def __init__(
        self,
        route: Route | None = None,
        *,
        mac_ports: frozenset[int] = WEB_PORTS,
        carry_loopback: bool = False,
    ) -> None:
        self.cloud: Route = route or CloudRoute()
        """The route it started with, which browsing goes back to when no other is in use."""
        self._route = self.cloud
        self._mac_ports = mac_ports
        self._carry_loopback = carry_loopback
        self._server: asyncio.Server | None = None
        self._connections: set[asyncio.Task[None]] = set()
        self._failures: dict[tuple[str, int], str] = {}

    @property
    def route(self) -> Route:
        """The route new connections take."""
        return self._route

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("The browsing proxy hasn't started.")
        return self._server.sockets[0].getsockname()[1]

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0, limit=_HEAD_LIMIT)

    def chrome_flags(self) -> list[str]:
        """Chrome's flags to browse through this proxy, with QUIC (UDP) off. WebRTC is kept to
        the proxy too, which carries no UDP, by the profile's preference (chrome.py)."""
        flags = [f"--proxy-server=http://127.0.0.1:{self.port}", "--disable-quic"]
        if self._carry_loopback:
            flags.append("--proxy-bypass-list=<-loopback>")
        return flags

    def explain(self, url: str, chrome_reason: str) -> str:
        """Chrome's reason for not opening `url`, or, where Chrome heard only that the proxy
        didn't open it, the reason Chrome would have given reaching the site itself."""
        if chrome_reason not in _MASKED:
            return chrome_reason
        try:
            address = urlsplit(url)
            port = address.port or (443 if address.scheme == "https" else 80)
        except ValueError:
            return chrome_reason
        return self._failures.get(((address.hostname or ""), port), chrome_reason)

    async def use(self, route: Route) -> None:
        """New connections take `route`; every open one is closed, so pages reconnect on it."""
        self._route = route
        await self.close_connections()

    async def close_connections(self) -> None:
        """Close every connection open through the proxy, returning once they are closed."""
        open_now = list(self._connections)
        for connection in open_now:
            connection.cancel()
        if open_now:
            await asyncio.wait(open_now)

    async def close(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return
        server.close()
        await self.close_connections()
        await server.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connection = asyncio.current_task()
        assert connection is not None
        self._connections.add(connection)
        upstream: Upstream | None = None
        try:
            try:
                async with asyncio.timeout(_HEAD_SECONDS):
                    head = await reader.readuntil(b"\r\n\r\n")
            except (TimeoutError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                return
            request = _request(head)
            if request is None:
                writer.write(_MALFORMED)
                return
            site = (request.host, request.port)
            if self._route.name == "mac" and request.port not in self._mac_ports:
                self._remember(site, "net::ERR_UNSAFE_PORT")
                if request.tunnel:
                    writer.write(_REFUSED)
                return
            try:
                async with asyncio.timeout(_OPEN_SECONDS):
                    upstream = await self._route.open(request.host, request.port)
            except (Refused, OSError) as error:
                mac_silent = self._route.name == "mac" and isinstance(error, TimeoutError)
                self._remember(site, MAC_DIDNT_ANSWER if mac_silent else _reason(error))
                if request.tunnel:
                    writer.write(_REFUSED if isinstance(error, Refused) else _FAILED)
                return
            # Forgotten only once the site opens: a second try still opening (Chrome may make
            # one) leaves the reason the first one failed for, which Chrome's page is told.
            self._failures.pop(site, None)
            if request.tunnel:
                writer.write(_TUNNELLED)
            await _relay(reader, writer, upstream, request)
        finally:
            self._connections.discard(connection)
            if upstream is not None:
                await upstream.close()
            await _closed(writer)

    def _remember(self, site: tuple[str, int], reason: str) -> None:
        self._failures[site] = reason
        while len(self._failures) > _REMEMBERED:
            del self._failures[next(iter(self._failures))]


def _reason(error: Refused | OSError) -> str:
    """The error Chrome would name reaching the site itself; a refused address as the firewall
    refuses it."""
    if isinstance(error, Refused | ConnectionRefusedError):
        return "net::ERR_CONNECTION_REFUSED"
    if isinstance(error, socket.gaierror):
        return "net::ERR_NAME_NOT_RESOLVED"
    if isinstance(error, TimeoutError):
        return "net::ERR_CONNECTION_TIMED_OUT"
    return "net::ERR_CONNECTION_FAILED"


@dataclass(frozen=True, slots=True)
class _Request:
    host: str
    port: int
    # CONNECT: after the proxy's answer, the bytes are the site's own (TLS, mostly).
    tunnel: bool
    # Plain HTTP: the request head as the site gets it.
    forwarded: bytes = b""


def _request(head: bytes) -> _Request | None:
    """What Chrome asked for in `head`, or None when it isn't a request the proxy carries."""
    lines = head.removesuffix(b"\r\n\r\n").split(b"\r\n")
    parts = lines[0].split(b" ")
    if len(parts) != 3 or not parts[2].startswith(b"HTTP/1."):
        return None
    method, target, version = (part.decode("ascii", "replace") for part in parts)
    try:
        if method == "CONNECT":
            address = urlsplit(f"//{target}")
            host, port = address.hostname, address.port
            if not host or port is None or not _HOST.fullmatch(host):
                return None
            return _Request(host=host, port=port, tunnel=True)
        address = urlsplit(target)
        host, port = address.hostname, address.port or 80
    except ValueError:
        return None
    if address.scheme != "http" or not host or not _HOST.fullmatch(host):
        return None
    path = (address.path or "/") + (f"?{address.query}" if address.query else "")
    headers = [line for line in lines[1:] if not _hop(line)]
    forwarded = b"\r\n".join(
        [f"{method} {path} {version}".encode(), *headers, b"Connection: close", b"", b""]
    )
    return _Request(host=host, port=port, tunnel=False, forwarded=forwarded)


async def _relay(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    upstream: Upstream,
    request: _Request,
) -> None:
    """Pass bytes both ways, each side's end passed on as a half-close, until both have ended or
    either breaks. For plain HTTP the site's answer ends the connection: the site was asked to
    close after it, and Chrome is told not to send another request on it."""
    one_response = not request.tunnel

    async def to_site() -> None:
        await upstream.write(request.forwarded)
        while data := await reader.read(_CHUNK):
            await upstream.write(data)
        await upstream.write_eof()

    async def to_chrome() -> None:
        if one_response:
            await _response_head(upstream, writer)
        while data := await upstream.read():
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()

    try:
        async with asyncio.TaskGroup() as both:
            sending = both.create_task(to_site())
            await to_chrome()
            if one_response:
                sending.cancel()
    except* OSError:
        pass


async def _response_head(upstream: Upstream, writer: asyncio.StreamWriter) -> None:
    """Pass the site's response head to Chrome saying the connection closes after this answer;
    informational (1xx) heads before it pass as they are, and the body follows as it comes."""
    buffered = b""
    while True:
        while b"\r\n\r\n" not in buffered:
            data = await upstream.read()
            if not data or len(buffered) > _HEAD_LIMIT:
                writer.write(buffered + data)
                return
            buffered += data
        head, buffered = buffered.split(b"\r\n\r\n", 1)
        lines = head.split(b"\r\n")
        if lines[0][9:10] == b"1":
            writer.write(head + b"\r\n\r\n")
            continue
        kept = [line for line in lines[1:] if not _hop(line)]
        closing = [b"Connection: close", b"Proxy-Connection: close"]
        writer.write(b"\r\n".join([lines[0], *kept, *closing, b"", b""]) + buffered)
        return


def _hop(line: bytes) -> bool:
    return line.split(b":", 1)[0].strip().lower() in _HOP


async def _closed(writer: asyncio.StreamWriter) -> None:
    """Close gracefully, or at once when the other side won't take what is left to send."""
    writer.close()
    try:
        async with asyncio.timeout(_CLOSE_SECONDS):
            await writer.wait_closed()
    except TimeoutError:
        writer.transport.abort()
    except OSError:
        pass
