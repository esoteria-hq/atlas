"""Every Chrome the service starts browses through its one proxy on loopback: pages load as
before, through the route in use, and nothing reaches a site around it or past its rules."""

import asyncio
import shlex
import socket
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from cloud_computer import browser_proxy
from cloud_computer.app import create_app
from cloud_computer.browser_proxy import WEB_PORTS, BrowserProxy, CloudRoute, Upstream
from cloud_computer.chrome import find_chrome
from cloud_computer.contracts import BrowsingRoute
from cloud_computer.keys import hash_of
from cloud_computer.mac_route import MacRoute
from tests.conftest import (
    ASKER,
    KEY,
    PRODUCTION_BUDGET,
    Recorded,
    local_proxy,
    public_or_loopback,
    service_on,
)


def test_chrome_loads_pages_through_the_proxys_route(tmp_path: Path, pages: str) -> None:
    # A page loading through the route is the subject, not how fast: the service's own budget.
    route = Recorded()
    with service_on(tmp_path, proxy=local_proxy(route), give_up_after=PRODUCTION_BUDGET) as service:
        opened = service.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})

    assert opened.status_code == 200
    assert "$40 per seat" in opened.json()["snapshot"]
    assert ("127.0.0.1", urlsplit(pages).port) in route.opened


def test_a_webrtc_page_is_offered_no_address(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/webrtc.html", **ASKER})
    deadline = time.monotonic() + 10
    while "gathering" in (
        snapshot := service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
    ):
        assert time.monotonic() < deadline, "Chrome never finished gathering addresses."
        time.sleep(0.2)

    assert "offered 0:" in snapshot, snapshot


def _recording_chrome(tmp_path: Path) -> tuple[Path, Path]:
    """The installed Chrome behind a script that writes the arguments it starts with: the
    script, and the file it writes them to, one per line."""
    arguments = tmp_path / "chrome-arguments.txt"
    executable = tmp_path / "chrome-wrapper"
    executable.write_text(
        "#!/bin/sh\n"
        + f"printf '%s\\n' \"$@\" > {shlex.quote(str(arguments))}\n"
        + f'exec {shlex.quote(str(find_chrome()))} "$@"\n'
    )
    executable.chmod(0o700)
    return executable, arguments


def test_chrome_runs_with_quic_off_and_only_the_proxy_to_reach_sites(
    tmp_path: Path, pages: str
) -> None:
    executable, arguments = _recording_chrome(tmp_path)
    proxy = local_proxy()
    app = create_app(
        data_dir=tmp_path / "service",
        key_hash=hash_of(KEY),
        headless=True,
        chrome=executable,
        browser_proxy=proxy,
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        opened = service.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})
        assert opened.status_code == 200
        listening = proxy.port
    flags = arguments.read_text().splitlines()

    assert "--disable-quic" in flags
    assert f"--proxy-server=http://127.0.0.1:{listening}" in flags
    # Chrome keeps only the last --disable-features, so there is one, with HTTPS-first off.
    [features] = [flag for flag in flags if flag.startswith("--disable-features=")]
    assert {"HttpsUpgrades", "HttpsFirstBalancedModeAutoEnable"} <= set(
        features.removeprefix("--disable-features=").split(",")
    )


def test_chrome_shows_no_unsupported_flag_bar(tmp_path: Path, pages: str) -> None:
    executable, arguments = _recording_chrome(tmp_path)
    with service_on(tmp_path / "service", chrome=executable) as service:
        opened = service.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})
        assert opened.status_code == 200
    flags = arguments.read_text().splitlines()

    assert any(flag.startswith("--disable-blink-features=") for flag in flags)
    assert "--test-type" in flags, (
        "Google Chrome puts a grey 'unsupported command-line flag' bar over every window started "
        "with --disable-blink-features, which the user sees when they take over Atlas's browser; "
        "--test-type keeps the flag and drops the bar."
    )


class _PlainHttpSite:
    """The Cloud route, with `plain-http.example` a site serving the local pages on port 80 and
    nothing on 443, as a site that never set up HTTPS."""

    name: BrowsingRoute = "cloud"

    def __init__(self, pages_port: int) -> None:
        self._pages_port = pages_port
        self._direct = CloudRoute(admits=public_or_loopback)

    async def open(self, host: str, port: int) -> Upstream:
        if host != "plain-http.example":
            return await self._direct.open(host, port)
        if port != 80:
            raise ConnectionRefusedError(f"{host} has nothing on port {port}.")
        return await self._direct.open("127.0.0.1", self._pages_port)


def test_a_site_serving_only_plain_http_opens_through_the_proxy(tmp_path: Path, pages: str) -> None:
    # Chrome 157 tried HTTPS first and failed the page (conformance's Mac route, 2026-11-05).
    route = _PlainHttpSite(urlsplit(pages).port or 80)
    with service_on(tmp_path, proxy=local_proxy(route), give_up_after=PRODUCTION_BUDGET) as service:
        url = "http://plain-http.example/pricing.html"
        opened = service.post("/browser/navigate", json={"url": url, **ASKER})

    assert opened.status_code == 200, opened.json()
    assert "$40 per seat" in opened.json()["snapshot"]


def test_chrome_on_the_mac_route_cant_reach_a_port_other_than_80_or_443(
    tmp_path: Path, pages: str
) -> None:
    url = f"{pages}/pricing.html"
    with service_on(tmp_path, proxy=local_proxy(Recorded("mac"), mac_ports=WEB_PORTS)) as service:
        opened = service.post("/browser/navigate", json={"url": url, **ASKER})

    assert opened.status_code == 502
    assert opened.json() == {"error": f"Couldn't open {url}: net::ERR_UNSAFE_PORT"}


def test_chrome_cant_reach_a_private_address(tmp_path: Path, pages: str) -> None:
    url = f"{pages}/pricing.html"
    # The Cloud route as it runs on the cloud computer: loopback is as private as the rest, and
    # refused as the firewall refuses a private address.
    with service_on(tmp_path, proxy=local_proxy(CloudRoute())) as service:
        opened = service.post("/browser/navigate", json={"url": url, **ASKER})

    assert opened.status_code == 502
    assert opened.json() == {"error": f"Couldn't open {url}: net::ERR_CONNECTION_REFUSED"}


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://nothing-here.invalid/", "net::ERR_NAME_NOT_RESOLVED"),
        ("https://nothing-here.invalid/", "net::ERR_NAME_NOT_RESOLVED"),
    ],
)
def test_a_page_the_proxy_cant_open_names_the_reason_chrome_would(
    service: TestClient, url: str, reason: str
) -> None:
    opened = service.post("/browser/navigate", json={"url": url, **ASKER})

    assert opened.status_code == 502
    assert opened.json() == {"error": f"Couldn't open {url}: {reason}"}


def test_a_second_try_at_a_site_still_opening_leaves_the_first_ones_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Chrome may open a second tunnel to the site while its page fails on the first: the second
    # wiped the first one's reason, and Chrome's own masked one was reported (CI, 2026-10-30).
    tries: list[str] = []
    second_opening = asyncio.Event()

    async def addresses(
        loop: asyncio.BaseEventLoop, host: str, port: int, **kwargs: Any
    ) -> list[Any]:
        tries.append(host)
        if len(tries) == 1:
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        second_opening.set()
        await asyncio.Event().wait()
        return []

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", addresses)
    proxy = local_proxy()
    url = "https://nothing-here.test/"
    connect = b"CONNECT nothing-here.test:443 HTTP/1.1\r\nHost: nothing-here.test:443\r\n\r\n"

    async def scenario() -> str:
        await _asked(proxy, connect)
        second = asyncio.create_task(_asked(proxy, connect))
        await second_opening.wait()
        explained = proxy.explain(url, "net::ERR_TUNNEL_CONNECTION_FAILED")
        second.cancel()
        return explained

    assert _through_proxy(proxy, scenario) == "net::ERR_NAME_NOT_RESOLVED"


async def _asked(proxy: BrowserProxy, request: bytes) -> bytes:
    """Everything the proxy answers `request` with, until it closes the connection."""
    reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
    writer.write(request)
    try:
        async with asyncio.timeout(5):
            return await reader.read()
    finally:
        writer.close()


def _through_proxy[T](proxy: BrowserProxy, scenario: Callable[[], Awaitable[T]]) -> T:
    async def run() -> T:
        await proxy.start()
        try:
            return await scenario()
        finally:
            await proxy.close()

    return asyncio.run(run())


def test_a_stalled_first_dns_address_does_not_block_a_reachable_site(
    monkeypatch: pytest.MonkeyPatch, pages: str
) -> None:
    resolve = asyncio.BaseEventLoop.getaddrinfo
    connect = asyncio.open_connection
    abandoned: list[str] = []

    async def addresses(
        loop: asyncio.BaseEventLoop, host: str, port: int, **kwargs: Any
    ) -> list[Any]:
        if host == "fallback.test":
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                for address in ("127.0.0.2", "127.0.0.1")
            ]
        return await resolve(loop, host, port, **kwargs)

    async def connection(
        host: str, port: int, **kwargs: Any
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if host == "127.0.0.2":
            try:
                await asyncio.Event().wait()
            finally:
                abandoned.append(host)
        return await connect(host, port, **kwargs)

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", addresses)
    monkeypatch.setattr(asyncio, "open_connection", connection)
    proxy = local_proxy()
    port = urlsplit(pages).port
    answer = _through_proxy(
        proxy,
        lambda: _asked(
            proxy,
            f"GET http://fallback.test:{port}/pricing.html HTTP/1.1\r\n"
            f"Host: fallback.test:{port}\r\nConnection: close\r\n\r\n".encode(),
        ),
    )
    assert b"$40 per seat" in answer
    assert abandoned == ["127.0.0.2"]


def test_a_private_dns_answer_refuses_every_address_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolve = asyncio.BaseEventLoop.getaddrinfo
    connect = asyncio.open_connection
    outgoing: list[str] = []

    async def addresses(
        loop: asyncio.BaseEventLoop, host: str, port: int, **kwargs: Any
    ) -> list[Any]:
        if host == "mixed.test":
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                for address in ("93.184.216.34", "127.0.0.1")
            ]
        return await resolve(loop, host, port, **kwargs)

    async def connection(
        host: str, port: int, **kwargs: Any
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if port == 443:
            outgoing.append(host)
            raise AssertionError("An unvalidated DNS answer reached the network")
        return await connect(host, port, **kwargs)

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", addresses)
    monkeypatch.setattr(asyncio, "open_connection", connection)
    proxy = BrowserProxy()
    answer = _through_proxy(
        proxy, lambda: _asked(proxy, b"CONNECT mixed.test:443 HTTP/1.1\r\n\r\n")
    )
    assert answer.startswith(b"HTTP/1.1 403")
    assert outgoing == []


@pytest.mark.parametrize(
    "target", ["127.0.0.1:22", "example.com:8080", "example.com:25", "[2606:4700::1]:853"]
)
def test_the_mac_route_is_refused_a_tunnel_to_any_port_but_80_or_443(target: str) -> None:
    route = Recorded("mac")
    proxy = BrowserProxy(route)

    answer = _through_proxy(
        proxy, lambda: _asked(proxy, f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())
    )

    assert answer.startswith(b"HTTP/1.1 403 ")
    assert route.opened == []


def test_the_mac_route_answers_plain_http_to_another_port_with_nothing() -> None:
    route = Recorded("mac")
    proxy = BrowserProxy(route)
    request = b"GET http://example.com:8080/ HTTP/1.1\r\nHost: example.com:8080\r\n\r\n"

    assert _through_proxy(proxy, lambda: _asked(proxy, request)) == b""
    assert route.opened == []


def test_a_site_the_sleeping_mac_never_opens_is_explained_as_the_mac_not_answering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def asleep(frame: bytes) -> None:
        pass

    monkeypatch.setattr(browser_proxy, "_OPEN_SECONDS", 0.2)
    proxy = BrowserProxy(MacRoute(asleep))
    connect = b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n"

    async def scenario() -> tuple[bytes, str]:
        answer = await _asked(proxy, connect)
        return answer, proxy.explain("https://example.com/", "net::ERR_TUNNEL_CONNECTION_FAILED")

    answer, reason = _through_proxy(proxy, scenario)

    assert answer.startswith(b"HTTP/1.1 502 ")
    assert reason == (
        "the user's Mac, which carries this browsing, didn't answer; it may be asleep"
    )


def test_the_cloud_route_tunnels_to_any_port_as_chrome_did_before_the_proxy(pages: str) -> None:
    route = Recorded()
    proxy = BrowserProxy(route)
    site = urlsplit(pages).netloc

    async def tunnel() -> bytes:
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
        writer.write(f"CONNECT {site} HTTP/1.1\r\n\r\n".encode())
        try:
            async with asyncio.timeout(5):
                return await reader.readuntil(b"\r\n\r\n")
        finally:
            writer.close()

    answer = _through_proxy(proxy, tunnel)

    assert answer.startswith(b"HTTP/1.1 200 ")
    assert route.opened == [("127.0.0.1", urlsplit(pages).port)]


def test_the_cloud_route_forwards_plain_http_to_any_port(pages: str) -> None:
    route = Recorded()
    proxy = BrowserProxy(route)
    site = urlsplit(pages).netloc
    request = f"GET {pages}/pricing.html HTTP/1.1\r\nHost: {site}\r\n\r\n".encode()

    answer = _through_proxy(proxy, lambda: _asked(proxy, request))

    assert answer.startswith(b"HTTP/1.0 200 ") or answer.startswith(b"HTTP/1.1 200 ")
    assert b"$40 per seat" in answer


@pytest.mark.parametrize(
    "host",
    [
        "169.254.169.254",  # instance metadata
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "100.64.0.1",  # CGNAT, so Tailscale
        "127.0.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "[::1]",
        "[fc00::1]",
        "[fe80::1]",
        "[::ffff:10.0.0.1]",
        "localhost",
    ],
)
def test_the_cloud_route_refuses_a_private_or_metadata_address(host: str) -> None:
    proxy = BrowserProxy()

    answer = _through_proxy(
        proxy, lambda: _asked(proxy, f"CONNECT {host}:443 HTTP/1.1\r\n\r\n".encode())
    )

    assert answer.startswith(b"HTTP/1.1 403 ")


def test_a_route_change_closes_every_open_connection(pages: str) -> None:
    first, second = Recorded(), Recorded()
    proxy = BrowserProxy(first)
    site = f"127.0.0.1:{urlsplit(pages).port}"

    async def tunnel() -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
        writer.write(f"CONNECT {site} HTTP/1.1\r\n\r\n".encode())
        assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200 ")
        return reader, writer

    async def scenario() -> None:
        reader, writer = await tunnel()
        with pytest.raises(TimeoutError):  # open, waiting on Chrome's first bytes
            async with asyncio.timeout(0.5):
                await reader.read(1)

        await proxy.use(second)

        async with asyncio.timeout(5):
            assert await reader.read() == b""
        writer.close()
        _, again = await tunnel()
        again.close()

    _through_proxy(proxy, scenario)
    assert first.opened == [("127.0.0.1", urlsplit(pages).port)]
    assert second.opened == [("127.0.0.1", urlsplit(pages).port)]
