"""Where Atlas sends a request on the user's word: an app at the user's own address (n8n,
ActiveCampaign) is reached at the address the user typed, and at whatever that server's sign-in
metadata names, so neither may be inside a network the server sits in. An address the user types
must be https on a public host (`address_refusal`), and every request such an app's client makes
goes through `PublicOnly`, which looks the name up and refuses any address that isn't public;
production pins the validated address (public_network.PublicTransport), closing the DNS-rebinding
window."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from atlas.authority import check_research

# The 6to4 relays' anycast block (deprecated by RFC 7526), which Python still counts as global.
_SIX_TO_FOUR_RELAYS = ipaddress.IPv4Network("192.88.99.0/24")
# IPv6 documentation (RFC 9637, 2024): only Python releases after it count it as not global.
_IPV6_DOCUMENTATION = ipaddress.IPv6Network("3fff::/20")
# NAT64's well-known prefix (RFC 6052): an IPv4 address in its last 32 bits.
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")

# How a name is looked up: its addresses, as words. Raises OSError when it isn't found.
type LookUp = Callable[[str, int], Awaitable[list[str]]]


class NotPublic(httpx.TransportError):
    """A request to a host that is not public: refused, nothing sent. Says which, plainly."""


def address_refusal(address: str) -> str | None:
    """Why Atlas won't sign in or call at `address`, which the user typed, in their words; None when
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
    """Why `host` is not one Atlas reaches on the user's word, in their words; None when it is a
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
    """Whether the IP address `address` is reachable on the public internet: global unicast, and
    not an IPv4 address wrapped in IPv6 (mapped, compatible or local-use NAT64, refused whatever
    they carry), nor a 6to4 or Teredo address carrying one that isn't public. Well-known NAT64,
    which an IPv6-only network's DNS64 answers for an IPv4-only site, is judged by the IPv4 address
    its gateway reaches. The browser service and the desktop's Mac route judge alike
    (`cloud_computer/tests/public_addresses.json`)."""
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64:
            return is_public(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
        carried = ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if carried is not None and not is_public(str(carried)):
            return False
        if ip.ipv4_mapped is not None or ip in _IPV6_DOCUMENTATION:
            return False
    elif ip in _SIX_TO_FOUR_RELAYS:
        return False
    # IPv6's reserved blocks are all outside 2000::/3: ::/8 holds IPv4-compatible and local-use
    # NAT64.
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def is_local_or_public(address: str) -> bool:
    """Whether the IP address `address` is safe for a self-hosted local or LAN connection:
    allows public, loopback, RFC1918 private, and Tailscale/CGNAT addresses, while always
    refusing link-local metadata (169.254.0.0/16, fe80::/10), multicast, unspecified, and
    reserved IPs."""
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64:
            return is_local_or_public(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
        if ip.ipv4_mapped is not None:
            return is_local_or_public(str(ip.ipv4_mapped))
        carried = ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if carried is not None and not is_local_or_public(str(carried)):
            return False
    # Python marks ::1 as reserved alongside loopback, so check loopback before reserved.
    if ip.is_loopback:
        return True
    return not (ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved)


def local_or_public_address_refusal(address: str) -> str | None:
    """Why Atlas won't reach `address` on self-hosted Atlas: allows http:// or https:// on
    localhost, LAN, or public hosts, while refusing credentials, query/fragment, invalid ports,
    and link-local metadata or unspecified IPs."""
    parts = urlsplit(address)
    if parts.scheme not in {"http", "https"}:
        return "it must start with http:// or https://."
    if parts.username is not None or parts.password is not None:
        return "leave any name or password out of it: you sign in on the app's own page."
    if parts.query or parts.fragment or "?" in address or "#" in address:
        return "leave anything after a ? or # out of it."
    try:
        host, _ = parts.hostname, parts.port
    except ValueError:
        host = None
    if not host:
        return "it has no host Atlas can read."
    named = host.strip("[]").rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(named)
    except ValueError:
        return None
    return None if is_local_or_public(str(literal)) else _blocked_metadata(host)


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


class LocalOrPublic(httpx.AsyncBaseTransport):
    """`inner`, for self-hosted HTTP/HTTPS requests to localhost, LAN, or public hosts: refuses
    link-local metadata (169.254.169.254, fe80::), multicast, and unspecified addresses before
    sending anything."""

    def __init__(
        self, inner: httpx.AsyncBaseTransport | None = None, *, look_up: LookUp = look_up
    ) -> None:
        self._inner = inner or httpx.AsyncHTTPTransport()
        self._look_up = look_up

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.scheme not in {"http", "https"}:
            raise NotPublic(
                f"{url.host} isn't reached over http or https, so Atlas won't.", request=request
            )
        named = url.host.strip("[]").rstrip(".").lower()
        try:
            literal = ipaddress.ip_address(named)
        except ValueError:
            literal = None
        if literal is not None:
            if not is_local_or_public(str(literal)):
                raise NotPublic(_blocked_metadata(url.host), request=request)
        else:
            default_port = 443 if url.scheme == "https" else 80
            try:
                async with asyncio.timeout(10):
                    addresses = await self._look_up(url.host, url.port or default_port)
            except TimeoutError as error:
                raise httpx.ConnectTimeout(
                    "The server's address lookup timed out.", request=request
                ) from error
            except OSError as error:
                raise httpx.ConnectError(f"{url.host} can't be found.", request=request) from error
            if not addresses or not all(is_local_or_public(address) for address in addresses):
                raise NotPublic(_blocked_metadata(url.host), request=request)
        check_research()
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def _inside(host: str) -> str:
    return f"{host} is on a private or local network, and Atlas reaches only public addresses."


def _blocked_metadata(host: str) -> str:
    return f"{host} is a link-local or unspecified address, and Atlas will not connect to it."
