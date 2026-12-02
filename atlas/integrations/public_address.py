"""Where Atlas sends a request on the rep's word: an app at the rep's own address (n8n,
ActiveCampaign) is reached at the address the rep typed, and at whatever that server's sign-in
metadata names, so neither may be inside a network the server sits in (its own loopback, the
cloud's metadata address, another rep's engine). An address the rep types must be https, carry no
name or password and nothing after a `?` or `#`, and its host must be a public name or address:
never `localhost`, a name of one label, or an address in a private, loopback, link-local, shared
or reserved range (`address_refusal`, said in the rep's words before anything is sent). Every
request such an app's HTTP client makes goes through `PublicOnly`, which asks the same of its
host and looks the name up first, refusing it when any address it answers is not public, so a
name the rep or a server gives can't point inside either.

Production connections use public_network.PublicTransport, which preserves the original host
for pooling and TLS and connects its socket to a validated literal IP, closing the DNS-rebinding
window. Injected transports serve boundary tests without real sockets."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from atlas.authority import check_research

# How a name is looked up: its addresses, as words. Raises OSError when it isn't found.
type LookUp = Callable[[str, int], Awaitable[list[str]]]


class NotPublic(httpx.TransportError):
    """A request to a host that is not public: refused, nothing sent. Says which, plainly."""


def address_refusal(address: str) -> str | None:
    """Why Atlas won't sign in or call at `address`, which the rep typed, in their words; None when
    it is an https address on a public host with no name, password, `?` or `#` in it."""
    parts = urlsplit(address)
    if parts.scheme != "https":
        return "it must start with https://."
    if parts.username is not None or parts.password is not None:
        return "leave any name or password out of it: you sign in on the app's own page."
    if parts.query or parts.fragment or "?" in address or "#" in address:
        return "leave anything after a ? or # out of it."
    try:
        # A port that isn't a number raises.
        host, _ = parts.hostname, parts.port
    except ValueError:
        host = None
    if not host:
        return "it has no host Atlas can read."
    return host_refusal(host)


def host_refusal(host: str) -> str | None:
    """Why `host` is not one Atlas reaches on the rep's word, in their words; None when it is a
    public name (of two labels or more, not `localhost`) or a public address."""
    named = host.strip("[]").rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(named)
    except ValueError:
        literal = None
    if literal is not None:
        return None if is_public(str(literal)) else _inside(host)
    if named == "localhost" or named.endswith(".localhost") or "." not in named:
        return _inside(host)
    return None


def is_public(address: str) -> bool:
    """Whether the IP address `address` is reachable on the public internet: not private,
    loopback, link-local, shared (carrier-grade NAT), multicast, reserved or unspecified, and,
    for an IPv6 address carrying an IPv4 one, nor is that."""
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        carried = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if carried is not None and not is_public(str(carried)):
            return False
    return ip.is_global and not ip.is_multicast


async def look_up(host: str, port: int) -> list[str]:
    """The addresses `host` answers, as the operating system finds them. Raises OSError when it
    finds none."""
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(address[4][0]) for address in found]


class PublicOnly(httpx.AsyncBaseTransport):
    """`inner`, for https requests to public hosts only: a host that isn't one, or a name any
    address of which isn't (looked up by `look_up`), is refused with `NotPublic` before anything
    is sent; a name that can't be found, with `httpx.ConnectError`."""

    def __init__(
        self, inner: httpx.AsyncBaseTransport | None = None, *, look_up: LookUp = look_up
    ) -> None:
        from atlas.integrations.public_network import PublicTransport

        self._inner = inner or PublicTransport(look_up=look_up)
        self._look_up = look_up

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.scheme != "https":
            raise NotPublic(
                f"{url.host} isn't reached over https, so Atlas won't.", request=request
            )
        refusal = host_refusal(url.host)
        if refusal is not None:
            raise NotPublic(refusal, request=request)
        try:
            async with asyncio.timeout(10):
                addresses = await self._look_up(url.host, url.port or 443)
        except TimeoutError as error:
            raise httpx.ConnectTimeout(
                "The server's address lookup timed out.", request=request
            ) from error
        except OSError as error:
            raise httpx.ConnectError(f"{url.host} can't be found.", request=request) from error
        if not addresses or not all(is_public(address) for address in addresses):
            raise NotPublic(_inside(url.host), request=request)
        check_research()
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def _inside(host: str) -> str:
    return f"{host} is on a private or local network, and Atlas reaches only public addresses."
