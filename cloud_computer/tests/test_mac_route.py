"""A Mac attaches a tunnel and the cloud computer's browsing goes through it: sites see the Mac's
far end while it is attached and the cloud's own address again once it goes, every open
connection moving at once; a newer tunnel replaces an older one; a tunnel that drops fails its
connections at once. A stand-in Mac (`tests/fake_mac.py`) plays the far end with real sockets."""

import os
import re
import socket
import socketserver
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from cloud_computer.browser_proxy import BrowserProxy
from cloud_computer.tunnel_frames import Reason
from tests.conftest import ASKER, KEY, local_proxy, service_on
from tests.fake_mac import FakeMac


@pytest.fixture
def service(tmp_path: Path) -> Iterator[TestClient]:
    with service_on(tmp_path) as client:
        yield client


@pytest.mark.parametrize("authorization", [None, "Bearer not-the-key", KEY])
def test_a_tunnel_without_the_profiles_key_is_refused(
    service: TestClient, authorization: str | None
) -> None:
    anonymous = TestClient(service.app)
    headers = {"Authorization": authorization} if authorization else {}

    with pytest.raises(WebSocketDisconnect) as refused:  # noqa: SIM117 - refused on connect
        with anonymous.websocket_connect("/tunnel", headers=headers):
            pass

    assert refused.value.code == 4403
    assert service.get("/browsing-route").json() == {"route": "cloud"}


def seen_from(page: str) -> str:
    """The address the address-echo page says it was asked from."""
    found = re.search(r"Seen from (\S+)", page)
    assert found, page
    return found.group(1)


def address_seen(service: TestClient, pages: str) -> str:
    opened = service.post("/browser/navigate", json={"url": f"{pages}/address", **ASKER})
    assert opened.status_code == 200, opened.text
    return seen_from(opened.json()["snapshot"])


def test_sites_see_the_tunnels_far_end_while_attached_and_the_direct_path_after(
    service: TestClient, pages: str
) -> None:
    mac = FakeMac(service).attach()
    assert service.get("/browsing-route").json() == {"route": "mac"}
    assert address_seen(service, pages) in mac.addresses

    mac.drop()

    assert service.get("/browsing-route").json() == {"route": "cloud"}
    assert address_seen(service, pages) not in mac.addresses


def stream_seen(service: TestClient, wanted: Callable[[str], bool]) -> str:
    """The address the open address-stream page shows, once it is one `wanted`."""
    deadline = time.monotonic() + 10
    while True:
        snapshot = service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
        found = re.search(r"Seen from (\S+)", snapshot)
        if found and wanted(found.group(1)):
            return found.group(1)
        assert time.monotonic() < deadline, f"The page never showed the address: {snapshot}"
        time.sleep(0.2)


def test_a_page_open_across_a_route_change_reconnects_on_the_new_route(
    service: TestClient, pages: str
) -> None:
    # The page holds one connection open and asks again on a new one only when it is closed.
    service.post("/browser/navigate", json={"url": f"{pages}/address-stream.html", **ASKER})
    stream_seen(service, lambda _: True)

    mac = FakeMac(service).attach()
    stream_seen(service, lambda seen: seen in mac.addresses)

    mac.drop()
    stream_seen(service, lambda seen: seen not in mac.addresses)


def test_a_second_tunnel_replaces_the_first_which_is_told_why(
    service: TestClient, pages: str
) -> None:
    first = FakeMac(service).attach()
    with FakeMac(service) as second:
        deadline = time.monotonic() + 5
        while first.closed is None:
            assert time.monotonic() < deadline, "The first tunnel was never closed."
            time.sleep(0.05)

        assert (first.closed.code, first.closed.reason) == (
            4409,
            "Another Mac's tunnel replaced this one.",
        )
        assert address_seen(service, pages) in second.addresses
        first.drop()
        assert service.get("/browsing-route").json() == {"route": "mac"}
        assert address_seen(service, pages) in second.addresses
    assert service.get("/browsing-route").json() == {"route": "cloud"}


def _tunnel_through(proxy: BrowserProxy, site: str) -> socket.socket:
    """A CONNECT to `site` through the proxy, as Chrome opens one, answered or not."""
    connection = socket.create_connection(("127.0.0.1", proxy.port), timeout=5)
    connection.sendall(f"CONNECT {site} HTTP/1.1\r\n\r\n".encode())
    return connection


@pytest.mark.parametrize("opened", [True, False])
def test_a_tunnel_that_drops_fails_its_connections_at_once(
    tmp_path: Path, pages: str, opened: bool
) -> None:
    proxy = local_proxy()
    with service_on(tmp_path, proxy=proxy) as service, FakeMac(service, silent=not opened) as mac:
        connection = _tunnel_through(proxy, urlsplit(pages).netloc)
        if opened:
            assert connection.recv(1024).startswith(b"HTTP/1.1 200 ")
        deadline = time.monotonic() + 5
        while not mac.opened:
            assert time.monotonic() < deadline, "The Mac was never asked to open the site."
            time.sleep(0.05)

        mac.drop()
        connection.settimeout(1)
        answered = b""
        while chunk := connection.recv(1024):
            answered += chunk
        connection.close()

    assert not answered.startswith(b"HTTP/1.1 200 ")


def test_challenges_met_through_the_tunnel_name_and_are_counted_with_the_mac_route(
    service: TestClient, pages: str
) -> None:
    with FakeMac(service):
        url = f"{pages}/cloudflare.html"
        page = service.post("/browser/navigate", json={"url": url, **ASKER}).json()

    assert page["challenge"]["route"] == "mac"
    routes = service.get("/challenges").json()["routes"]
    [day] = routes["mac"]  # the service's day, even past midnight UTC
    assert routes == {"mac": {day: {"127.0.0.1": {"cloudflare": 1}}}}


@pytest.mark.parametrize(
    ("reason", "chrome_reason"),
    [
        ("resolve_failed", "net::ERR_NAME_NOT_RESOLVED"),
        ("refused_address", "net::ERR_CONNECTION_REFUSED"),
        ("refused_port", "net::ERR_CONNECTION_REFUSED"),
        ("too_many_streams", "net::ERR_CONNECTION_FAILED"),
    ],
)
def test_a_site_the_mac_couldnt_open_names_the_reason_chrome_would(
    service: TestClient, pages: str, reason: Reason, chrome_reason: str
) -> None:
    url = f"{pages}/pricing.html"
    with FakeMac(service, refuse=reason):
        opened = service.post("/browser/navigate", json={"url": url, **ASKER})

    assert opened.status_code == 502
    assert opened.json() == {"error": f"Couldn't open {url}: {chrome_reason}"}


@pytest.fixture
def echo() -> Iterator[str]:
    """A site that sends back every byte it is sent, then closes once its caller has."""

    class Echo(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            while data := self.request.recv(65536):
                self.request.sendall(data)

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Echo)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_a_stream_far_larger_than_the_credit_crosses_whole_both_ways(
    tmp_path: Path, echo: str
) -> None:
    sent = os.urandom(3 * 1024 * 1024)
    proxy = local_proxy()
    with service_on(tmp_path, proxy=proxy) as service, FakeMac(service) as mac:
        connection = _tunnel_through(proxy, echo)
        assert connection.recv(1024).startswith(b"HTTP/1.1 200 ")

        def send() -> None:
            connection.sendall(sent)
            connection.shutdown(socket.SHUT_WR)

        sending = threading.Thread(target=send)
        sending.start()
        received = bytearray()
        while chunk := connection.recv(65536):
            received += chunk
        sending.join()
        connection.close()

    assert received == sent
    assert not mac.overrun


def test_the_tunnel_answers_a_ping(service: TestClient) -> None:
    with FakeMac(service) as mac:
        mac.ping(7)
        deadline = time.monotonic() + 5
        while not mac.pongs:
            assert time.monotonic() < deadline, "The ping was never answered."
            time.sleep(0.05)

    assert mac.pongs == [7]
