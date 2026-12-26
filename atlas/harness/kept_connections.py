"""Letting go of kept connections that may be dead, and ending soon a call sent on one that is.
The pool asks a kept connection only whether the server closed it; one the computer slept through,
or whose network it has left, says nothing, and a call sent on it would wait out the model's whole
time to begin answering (`ExecutionPolicy.model_first_token_seconds`)."""

import contextlib
import socket
import sys
import time
from collections.abc import Iterator
from ipaddress import ip_address
from typing import cast

import httpcore2
import httpx2

# A monotonic clock stops while the computer sleeps (macOS, Linux) and the wall clock doesn't. A
# wall clock set by hand looks the same, and costs one new connection.
_SLEPT_SECONDS = 1.0

# How long a kept connection may go without its server's computer acknowledging what was sent. The
# system acknowledges, so a model that thinks for minutes doesn't run it out. Python names only
# Linux's: TCP_USER_TIMEOUT in milliseconds (tcp(7)), TCP_RXT_CONNDROPTIME in seconds (Apple's
# netinet/tcp.h) and TCP_MAXRT in seconds (Windows' ws2ipdef.h).
_UNHEARD_SECONDS = 15
_UNHEARD = {
    "linux": (18, _UNHEARD_SECONDS * 1000),
    "darwin": (0x80, _UNHEARD_SECONDS),
    "win32": (5, _UNHEARD_SECONDS),
}


def _wall() -> float:
    return time.time()  # noqa: TID251 - compared with the monotonic clock to see a sleep


def _drift() -> float:
    return _wall() - time.monotonic()  # real clock: compared with the wall clock to see a sleep


def _way_out(peer: str) -> str | None:
    """The computer's own address on the network a new connection to `peer` would leave by; None
    without one. Sends nothing: connecting a datagram socket only picks its route."""
    family = socket.AF_INET6 if ip_address(peer).version == 6 else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as probe:
            probe.connect((peer, 9))
            return probe.getsockname()[0]
    except OSError:
        return None


def let_go_when_stale(
    client: httpx2.AsyncClient, inner: httpx2.AsyncBaseTransport | None = None
) -> None:
    """Before each of `client`'s requests, close its idle connections if the computer has slept or
    changed network since the one before. `inner` is the transport under the client's own when
    that one wraps it."""
    pools = list(_pools(client, inner))
    if pools:
        last = _LastHeard(pools)
        client.event_hooks = {"request": [last.before], "response": [last.after]}


def _pools(
    client: httpx2.AsyncClient, inner: httpx2.AsyncBaseTransport | None
) -> Iterator[httpcore2.AsyncConnectionPool]:
    own = inner or client._transport  # pyright: ignore[reportPrivateUsage] - httpx2 names no public way to a pool
    proxied = client._mounts.values()  # pyright: ignore[reportPrivateUsage] - the environment's proxies, as above
    for transport in (own, *proxied):
        if isinstance(transport, httpx2.AsyncHTTPTransport):
            pool = transport._pool  # pyright: ignore[reportPrivateUsage] - httpx2 names no public way
            yield cast(httpcore2.AsyncConnectionPool, pool)


def _on_this_computer(peer: str) -> bool:
    return ip_address(peer).is_loopback


def _end_when_unheard(connection: socket.socket | None) -> None:
    option = _UNHEARD.get(sys.platform)
    if connection is None or option is None:
        return
    with contextlib.suppress(OSError):
        connection.setsockopt(socket.IPPROTO_TCP, *option)


class _LastHeard:
    def __init__(self, pools: list[httpcore2.AsyncConnectionPool]) -> None:
        self._pools = pools
        self._drift = _drift()
        self._addresses: tuple[str, str] | None = None

    async def before(self, _: httpx2.Request) -> None:
        drift = _drift()
        slept = abs(drift - self._drift) > _SLEPT_SECONDS
        self._drift = drift
        moved = self._addresses is not None and _way_out(self._addresses[1]) != self._addresses[0]
        if not (slept or moved):
            return
        for pool in self._pools:
            for connection in pool.connections:
                # A call assigned to it but not yet sent finds it closed and takes another.
                if connection.is_idle():
                    await connection.aclose()

    async def after(self, response: httpx2.Response) -> None:
        stream = response.extensions.get("network_stream")
        if not isinstance(stream, httpcore2.AsyncNetworkStream):
            return
        ours, theirs = (stream.get_extra_info(which) for which in ("client_addr", "server_addr"))
        self._addresses = (ours[0], theirs[0]) if ours and theirs else None
        # Nothing is lost on this computer, and a busy model server on it may not read for a while.
        if theirs and not _on_this_computer(theirs[0]):
            _end_when_unheard(stream.get_extra_info("socket"))
