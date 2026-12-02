"""Isolated keyed services and real headless task browsers against local HTTP fixture pages."""

import functools
import http.server
import shlex
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.browser_proxy import BrowserProxy, CloudRoute, Route, Upstream
from cloud_computer.browsing_place import CloudExit
from cloud_computer.chrome import find_chrome
from cloud_computer.contracts import BrowsingRoute
from cloud_computer.keys import hash_of
from cloud_computer.public_address import IPAddress, is_public

KEY = "cloud-computer-key-for-tests"
PAGES = Path(__file__).parent / "pages"
_PAGE_SIGNALS: dict[str, str] = {}
# Who is asking, as the engine names itself on every request.
ASKER = {"session_id": "s1", "trigger": "chat"}


# Short deadline scenarios use this budget; the service's own default is 25 s.
GIVE_UP_AFTER = 3.0
# The service's own budget, for scenarios whose subject isn't how long a step takes: under a
# short one a busy machine fails them (one Chrome per CPU took over three seconds to navigate).
PRODUCTION_BUDGET = 25.0


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--shard",
        default="1/1",
        help="i/n: run only the i-th of n equal parts of the tests (CI runs them side by side)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep every n-th test from the i-th on, as the engine's tests are split: dealt one by one,
    each part gets a share of every file, so slow and fast files spread evenly."""
    shard = str(config.getoption("shard"))
    index, _, count = shard.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        raise pytest.UsageError(f"--shard takes i/n with 1 <= i <= n, not {shard!r}")
    part, parts = int(index) - 1, int(count)
    config.hook.pytest_deselected(
        items=[item for position, item in enumerate(items) if position % parts != part]
    )
    items[:] = [item for position, item in enumerate(items) if position % parts == part]


@pytest.fixture(autouse=True)
def isolated_service_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Local fixtures never inherit production provider credentials or authenticated proxies."""
    for name in (
        "OPENAI_API_KEY",
        "MOONSHOT_API_KEY",
        "DEEPSEEK_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPGRAM_API_KEY",
        "TAVILY_API_KEY",
        "BLITZ_API_KEY",
        "http_proxy",
        "HTTP_PROXY",
        "https_proxy",
        "HTTPS_PROXY",
        "no_proxy",
        "NO_PROXY",
        "PIP_INDEX_URL",
        "PIP_EXTRA_INDEX_URL",
    ):
        monkeypatch.delenv(name, raising=False)


# The local test pages listen on a port the system picks.
ANY_PORT = frozenset(range(1, 65536))


def public_or_loopback(address: IPAddress) -> bool:
    return address.is_loopback or is_public(address)


def local_proxy(
    route: Route | None = None, *, mac_ports: frozenset[int] = ANY_PORT
) -> BrowserProxy:
    """The browsing proxy, carrying Chrome's loopback test pages too (Chrome sends loopback
    around a proxy unless told otherwise), on the Mac route too on whatever port they listen on."""
    return BrowserProxy(
        route or CloudRoute(admits=public_or_loopback), mac_ports=mac_ports, carry_loopback=True
    )


class Recorded:
    """The Cloud route to the local pages, under `name`, noting every site it opens."""

    def __init__(self, name: BrowsingRoute = "cloud") -> None:
        self.name: BrowsingRoute = name
        self.opened: list[tuple[str, int]] = []
        self._direct = CloudRoute(admits=public_or_loopback)

    async def open(self, host: str, port: int) -> Upstream:
        self.opened.append((host, port))
        return await self._direct.open(host, port)


def service_on(
    data_dir: Path,
    *,
    give_up_after: float = GIVE_UP_AFTER,
    proxy: BrowserProxy | None = None,
    cloud_exit: CloudExit | None = None,
    holder_quiet_after: float = 120.0,
    chrome: Path | None = None,
) -> TestClient:
    """The service on `data_dir`, sending the cloud computer's key; Chrome (`chrome`, the
    installed one unless given one) starts as it opens and browses through `proxy` (the local
    pages' proxy unless given one), from where `cloud_exit` says the Cloud route comes out
    (nowhere looked up unless given one)."""
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        headless=True,
        chrome=chrome,
        give_up_after=give_up_after,
        browser_proxy=proxy or local_proxy(),
        cloud_exit=cloud_exit,
        holder_quiet_after=holder_quiet_after,
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


@pytest.fixture(scope="session")
def pages() -> Iterator[str]:
    """The base address of the local test pages, e.g. `http://127.0.0.1:52011`."""
    handler = functools.partial(_QuietHandler, directory=str(PAGES))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "cloud-computer-data"


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    """Functional Chrome scenarios; deadline tests select their own short operation budget."""
    with service_on(data_dir, give_up_after=PRODUCTION_BUDGET) as client:
        yield client


@pytest.fixture
def service_with_pages_behind_running(data_dir: Path, tmp_path: Path) -> Iterator[TestClient]:
    """The service, its Chrome keeping a hidden tab's process at normal priority, for a test that
    waits on a page behind (a parked one) to change. On a busy Mac a hidden tab's process is
    dropped to background priority (`ps` pri 4) and gets no CPU at all for 15 s and more (seen
    2026-11-16 at load 120-400), so such a test would wait on the machine's load, not on Atlas."""
    wrapper = tmp_path / "chrome-pages-behind-running"
    chrome = shlex.quote(str(find_chrome()))
    wrapper.write_text(f'#!/bin/sh\nexec {chrome} --disable-renderer-backgrounding "$@"\n')
    wrapper.chmod(0o700)
    with service_on(data_dir, give_up_after=PRODUCTION_BUDGET, chrome=wrapper) as client:
        yield client


@pytest.fixture
def page_signal() -> str:
    """An independent test site's change, dispatched only after the test finishes setup."""
    return uuid4().hex


def apply_page_change(pages: str, signal: str) -> None:
    """Ask the external test site to change and await its browser-side acknowledgment."""
    with httpx.Client(base_url=pages, timeout=5) as site:
        assert site.post(f"/page-signals/{signal}").status_code == 204
        deadline = time.monotonic() + 15
        while site.get(f"/page-signals/{signal}").text != "applied":
            assert time.monotonic() < deadline, "The test page didn't acknowledge its change."
            time.sleep(0.05)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Serves `tests/pages/`; `/never-loads` answers nothing for a minute, as a stuck site,
    `/answer-after?ms=N` answers after N milliseconds, as a site's slow save, `/half-page` sends
    a page's start and holds the rest, as a document still arriving,
    `/refuses-<status>` answers that status with a small page, as a site refusing Atlas, and
    `/address` and `/address-stream` say the address the page was asked from, as a site sees it:
    once, or as server-sent events on a connection kept open."""

    def do_GET(self) -> None:
        seen = f"Seen from {self.client_address[0]}:{self.client_address[1]}"
        if self.path == "/address":
            self._answer(f"<!doctype html><title>Address seen</title><p>{seen}</p>".encode())
            return
        if self.path == "/accept-language":
            self._answer(str(self.headers.get("Accept-Language")).encode())
            return
        if self.path == "/user-agent":
            self._answer(str(self.headers.get("User-Agent")).encode())
            return
        if self.path == "/address-stream":
            self._address_stream(seen)
            return
        visited = parse_qs(urlsplit(self.path).query).get("visit_signal")
        if visited:
            _PAGE_SIGNALS[visited[0]] = "visited"
        if self.path.startswith("/page-signals/"):
            signal = self.path.removeprefix("/page-signals/")
            body = _PAGE_SIGNALS.get(signal, "wait").encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if urlsplit(self.path).path == "/held-export":
            self._held_export()
            return
        if urlsplit(self.path).path == "/slow-export":
            signal = parse_qs(urlsplit(self.path).query).get("signal", [""])[0]
            _PAGE_SIGNALS[signal] = str(int(_PAGE_SIGNALS.get(signal, "0")) + 1)
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Disposition", 'attachment; filename="slow.csv"')
            self.send_header("Content-Length", "24")
            self.end_headers()
            try:
                for part in (b"name\nPri", b"ya\nDana\n", b"Rosa\nLee"):
                    self.wfile.write(part)
                    self.wfile.flush()
                    if "fail" in parse_qs(urlsplit(self.path).query):
                        self.close_connection = True
                        return
                    time.sleep(2)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path.startswith("/never-loads"):
            time.sleep(60)
            return
        if self.path == "/half-page":
            self._half_page()
            return
        if urlsplit(self.path).path == "/answer-after":
            time.sleep(int(parse_qs(urlsplit(self.path).query)["ms"][0]) / 1000)
            self._answer(b"answered")
            return
        if self.path.startswith("/refuses-"):
            status = int(urlsplit(self.path).path.removeprefix("/refuses-"))
            body = b"<!doctype html><title>Not for you</title><p>Access denied</p>"
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def _held_export(self) -> None:
        """Complete an existing download only after a later independent website action."""
        signal = parse_qs(urlsplit(self.path).query)["signal"][0]
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Length", "11")
        self.end_headers()
        try:
            self.wfile.write(b"name\n")
            self.wfile.flush()
            deadline = time.monotonic() + 10
            while _PAGE_SIGNALS.get(signal) != "go":
                if time.monotonic() >= deadline:
                    self.close_connection = True
                    return
                time.sleep(0.01)
            self.wfile.write(b"Priya\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _half_page(self) -> None:
        """The start of a page, the rest held back for a minute: a document still being parsed."""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        try:
            self.wfile.write(
                b"<!doctype html><title>Half</title><p>Standard: $14 per seat" + b" " * 2048
            )
            self.wfile.flush()
            time.sleep(60)
        except OSError:
            return

    def _answer(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _address_stream(self, seen: str) -> None:
        """The address, then the connection held open (for a minute at most) until it breaks."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(f"retry: 200\n\ndata: {seen}\n\n".encode())
            for _ in range(200):
                self.wfile.flush()
                time.sleep(0.3)
                self.wfile.write(b": still here\n\n")
        except OSError:
            return

    def do_POST(self) -> None:
        if not self.path.startswith("/page-signals/"):
            self.send_error(404)
            return
        signal = self.path.removeprefix("/page-signals/")
        applied = signal.endswith("/applied")
        _PAGE_SIGNALS[signal.removesuffix("/applied")] = "applied" if applied else "go"
        self.send_response(204)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass
