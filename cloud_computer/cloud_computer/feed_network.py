"""Anonymous HTTPS feed sockets pin DNS-approved public destinations while retaining TLS names."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from typing import cast
from urllib.parse import parse_qsl, urlsplit

import httpcore

from cloud_computer.public_address import is_public

Resolve = Callable[[str, int], Awaitable[tuple[str, ...]]]


# A query string is part of many public feeds' addresses (YouTube's channel_id, Google News's
# q, WordPress's feed); one naming a key or token is a private feed.
SIGN_IN_WORDS = frozenset(
    {"token", "access_token", "auth", "key", "api_key", "apikey", "password", "secret", "sig"}
)


def public_url(url: str) -> str:
    parsed = urlsplit(url)
    if (
        len(url) > 2048
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in {None, 443}
        or parsed.fragment
        or any(ord(c) <= 32 for c in url)
    ):
        raise ValueError("Use a public HTTPS feed address without a sign-in or a fragment.")
    if any(name.lower() in SIGN_IN_WORDS for name, _ in parse_qsl(parsed.query)):
        raise ValueError("Use a public feed: this address carries a key or token.")
    return url


async def resolve_public(host: str, port: int) -> tuple[str, ...]:
    answers = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return tuple(dict.fromkeys(str(answer[4][0]) for answer in answers))


class FeedNetwork(httpcore.AsyncNetworkBackend):
    def __init__(
        self, resolve: Resolve = resolve_public, sockets: httpcore.AsyncNetworkBackend | None = None
    ) -> None:
        self.resolve = resolve
        self.sockets: httpcore.AsyncNetworkBackend = sockets or cast(
            httpcore.AsyncNetworkBackend, httpcore.AnyIOBackend()
        )

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore's network backend interface names it so
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await self.resolve(host, port)
        if not addresses or len(addresses) > 64:
            raise ValueError("Feed DNS did not return bounded public destinations.")
        for value in addresses:
            if not is_public(ipaddress.ip_address(value)):
                raise ValueError("Feed DNS contains a private, metadata or non-public destination.")
        # The socket receives the checked literal, so it cannot resolve a rebound hostname.
        # HTTPCore upgrades this stream with the original hostname and verified TLS context.
        return await self.sockets.connect_tcp(
            addresses[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )
