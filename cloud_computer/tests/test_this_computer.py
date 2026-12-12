"""Atlas's Chrome on the user's own computer (`serve --this-computer`): headless, saying no
"Headless" in its user agent, browsing only public sites (and private ones when allowed), and
serving only the browser's routes. Taken over in the Screen as it runs; its window shown to the
user: test_this_computer_window."""

import asyncio
import sys
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from httpx2 import Response

import cloud_computer.app as app_module
import cloud_computer.browser_proxy as browser_proxy
from cloud_computer.app import create_app
from cloud_computer.browser_proxy import BrowserProxy, Upstream
from cloud_computer.chrome import reduced_user_agent
from cloud_computer.cli import main
from cloud_computer.keys import hash_of
from cloud_computer.routes import ROUTES
from cloud_computer.this_computer import (
    NOT_THE_BROWSERS,
    ONLY_BROWSES,
    ThisComputer,
    chrome_cant_start,
)
from tests.conftest import KEY, PRODUCTION_BUDGET

TASK = {"session_id": "here", "task_id": "here", "trigger": "chat"}


def on_this_computer(
    data_dir: Path,
    here: ThisComputer | None = None,
    *,
    proxy: BrowserProxy | None = None,
    chrome: Path | None = None,
    browser_limit: int = 4,
) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        this_computer=here or ThisComputer(),
        chrome=chrome,
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=proxy,
        browser_limit=browser_limit,
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


def hosted(data_dir: Path) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        headless=True,
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=BrowserProxy(),
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


def page_seen(pages: str, signal: str) -> bool:
    return httpx.get(f"{pages}/page-signals/{signal}").text == "visited"


def navigate(service: TestClient, url: str, asker: dict[str, str] = TASK) -> Response:
    return service.post("/browser/navigate", json={**asker, "url": url})


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_on_this_computer_a_page_the_computer_serves_itself_is_refused(
    data_dir: Path, pages: str, page_signal: str, host: str
) -> None:
    url = f"{pages.replace('127.0.0.1', host)}/pricing.html?visit_signal={page_signal}"
    with on_this_computer(data_dir) as service:
        opened = navigate(service, url)

    assert opened.status_code == 502
    assert opened.json() == {"error": f"Couldn't open {url}: net::ERR_CONNECTION_REFUSED"}
    assert not page_seen(pages, page_signal)


def test_on_a_cloud_computer_a_loopback_page_still_goes_around_the_proxy(
    data_dir: Path, pages: str
) -> None:
    with hosted(data_dir) as service:
        opened = navigate(service, f"{pages}/pricing.html")

    assert opened.status_code == 200, opened.text


@pytest.mark.parametrize(
    "url",
    ["http://192.168.1.1/", "http://10.0.0.1/", "http://169.254.169.254/latest/meta-data/"],
)
def test_on_this_computer_chrome_cant_open_private_or_metadata_addresses(
    data_dir: Path, url: str
) -> None:
    with on_this_computer(data_dir) as service:
        opened = navigate(service, url)

    assert opened.status_code == 502
    assert opened.json() == {"error": f"Couldn't open {url}: net::ERR_CONNECTION_REFUSED"}


PUBLIC = ["93.184.215.14", "1.1.1.1", "[2606:4700:4700::1111]"]
PRIVATE = ["10.0.0.5", "172.16.3.4", "192.168.1.1", "[fd12:3456::1]"]
NEVER = [
    "127.0.0.1",
    "[::1]",
    "0.0.0.0",
    "169.254.1.1",
    "[fe80::1]",
    "100.64.0.1",
    "[::ffff:192.168.1.1]",
    # Cloud metadata: AWS, ECS tasks, AWS over IPv6, Alibaba, and Azure's (a public address).
    "169.254.169.254",
    "169.254.170.2",
    "[fd00:ec2::254]",
    "100.100.100.200",
    "168.63.129.16",
]


def _connections_tried(
    here: ThisComputer, host: str, monkeypatch: pytest.MonkeyPatch
) -> tuple[bytes, list[str]]:
    tried: list[str] = []

    async def unreachable(addresses: list[str], port: int) -> Upstream:
        tried.extend(addresses)
        raise ConnectionRefusedError

    monkeypatch.setattr(browser_proxy, "_connect_addresses", unreachable)
    proxy = here.proxy()

    async def ask() -> bytes:
        await proxy.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            writer.write(f"CONNECT {host}:443 HTTP/1.1\r\n\r\n".encode())
            try:
                async with asyncio.timeout(5):
                    return await reader.read()
            finally:
                writer.close()
        finally:
            await proxy.close()

    return asyncio.run(ask()), tried


@pytest.mark.parametrize("host", PUBLIC)
def test_the_proxy_on_this_computer_carries_a_public_address(
    host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer, tried = _connections_tried(ThisComputer(), host, monkeypatch)

    assert answer.startswith(b"HTTP/1.1 502 ")
    assert tried == [host.strip("[]")]


@pytest.mark.parametrize("host", PRIVATE)
def test_a_private_address_is_refused_unless_private_networks_are_allowed(
    host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused, never_tried = _connections_tried(ThisComputer(), host, monkeypatch)
    allowed, tried = _connections_tried(ThisComputer(private_networks=True), host, monkeypatch)

    assert refused.startswith(b"HTTP/1.1 403 ")
    assert never_tried == []
    assert allowed.startswith(b"HTTP/1.1 502 ")
    assert tried == [host.strip("[]")]


@pytest.mark.parametrize("host", NEVER)
@pytest.mark.parametrize("private_networks", [False, True])
def test_loopback_link_local_and_cloud_metadata_are_always_refused(
    host: str, private_networks: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer, tried = _connections_tried(
        ThisComputer(private_networks=private_networks), host, monkeypatch
    )

    assert answer.startswith(b"HTTP/1.1 403 ")
    assert tried == []


def _served(
    arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, object]:
    built: dict[str, object] = {}

    def create_app(**given: object) -> None:
        built.update(given)

    def run(*_: object, **__: object) -> None:
        pass

    monkeypatch.setattr(app_module, "create_app", create_app)
    monkeypatch.setattr(uvicorn, "run", run)
    key = tmp_path / "key.sha256"
    key.write_text(hash_of(KEY))
    main(["serve", "--data-dir", str(tmp_path / "data"), "--key-hash-file", str(key), *arguments])
    return built


def test_serve_this_computer_starts_the_service_for_the_users_own_computer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _served(["--this-computer"], tmp_path, monkeypatch)
    allowing = _served(["--this-computer", "--allow-private-networks"], tmp_path, monkeypatch)

    assert built["this_computer"] == ThisComputer(private_networks=False)
    assert built["cloud_exit"] is None
    assert built["desktop"] is None
    assert allowing["this_computer"] == ThisComputer(private_networks=True)
    assert _served([], tmp_path, monkeypatch)["this_computer"] is None


@pytest.mark.parametrize(
    "arguments",
    [
        ["--allow-private-networks"],
        ["--this-computer", "--screen-socket", "/tmp/screen"],
        ["--this-computer", "--terminal-socket", "/tmp/terminal"],
    ],
)
def test_serve_refuses_what_the_users_own_computer_has_no_use_for(
    arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit) as refused:
        _served(arguments, tmp_path, monkeypatch)

    assert refused.value.code == 2


def test_the_user_agent_carries_the_major_version_chrome_reports(tmp_path: Path) -> None:
    chrome = tmp_path / "chrome"
    chrome.write_text('#!/bin/sh\necho "Google Chrome 158.0.8127.88 "\n')
    chrome.chmod(0o700)

    said = reduced_user_agent(chrome, platform="linux")

    assert said == (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Safari/537.36"
    )
    assert "Macintosh; Intel Mac OS X 10_15_7" in reduced_user_agent(chrome, platform="darwin")
    assert reduced_user_agent(chrome, platform="win32") == (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Safari/537.36"
    )


def test_windows_chrome_with_silent_version_stdout_reads_sibling_version_dir(
    tmp_path: Path,
) -> None:
    app_dir = tmp_path / "Application"
    app_dir.mkdir()
    chrome = app_dir / "chrome.exe"
    chrome.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    chrome.chmod(0o700)
    (app_dir / "136.0.7103.93").mkdir()
    (app_dir / "137.0.7151.40").mkdir()

    assert reduced_user_agent(chrome, platform="win32") == (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/137.0.0.0 Safari/537.36"
    )


NOT_BROWSING = sorted(
    (path, route.method) for path, route in ROUTES.items() if path.startswith(NOT_THE_BROWSERS)
)


def test_every_route_that_isnt_the_browsers_is_refused_on_this_computer(data_dir: Path) -> None:
    assert {path.split("/")[1] for path, _ in NOT_BROWSING} == {
        "terminal",
        "files",
        "home",
        "repositories",
        "coding",
        "computer",
    }
    with on_this_computer(data_dir) as service:
        for path, method in NOT_BROWSING:
            answer = service.request(method, path, json={**TASK, "command": "echo hi"})
            assert answer.status_code == 403, (path, answer.text)
            assert answer.json() == {"error": ONLY_BROWSES}, path


def test_a_chrome_that_cant_start_is_refused_in_words_that_name_atlas_chrome_and_the_fix(
    data_dir: Path, tmp_path: Path
) -> None:
    chrome = tmp_path / "chrome"
    chrome.write_text(
        '#!/bin/sh\n[ "$1" = --version ] && { echo "Google Chrome 158.0.8127.88"; exit 0; }\n'
        "kill -ABRT $$\n"
    )
    chrome.chmod(0o700)

    with on_this_computer(data_dir, chrome=chrome) as service:
        opened = navigate(service, "https://93.184.215.14/")

    expected = (
        "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here."
        if sys.platform == "darwin"
        else (
            "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here. "
            "Running Atlas's install command again starts its Chrome once and says what to fix."
        )
    )
    assert opened.status_code == 424, opened.text
    assert opened.json() == {"error": expected}


def test_on_a_mac_the_refusal_promises_nothing_of_the_installer_which_never_starts_chrome() -> None:
    assert chrome_cant_start("darwin") == (
        "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here."
    )
    assert chrome_cant_start("linux") == (
        "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here. "
        "Running Atlas's install command again starts its Chrome once and says what to fix."
    )
    assert chrome_cant_start("win32") == chrome_cant_start("linux")


def test_a_cloud_computer_serves_those_routes(data_dir: Path) -> None:
    with hosted(data_dir) as service:
        for path, method in NOT_BROWSING:
            answer = service.request(method, path, json={})
            assert answer.status_code != 403, (path, answer.text)
        ran = service.post("/terminal/run", json={**TASK, "command": "echo hi", "timeout": 10})

    assert ran.status_code == 200, ran.text


def test_the_browser_and_the_screens_control_are_still_served(data_dir: Path) -> None:
    with on_this_computer(data_dir) as service:
        assert service.get("/screen/control", params={"task_id": "here"}).json()["holder"] == (
            "atlas"
        )
        assert service.get("/browsing-route").json() == {"route": "cloud"}
        for path in ("/parked/send", "/parked/release", "/parked/show"):
            answer = service.post(path, json={**TASK, "parked_id": "none"})
            assert answer.status_code != 403, (path, answer.text)
            assert answer.json() != {"error": ONLY_BROWSES}, path


def test_a_screen_ticket_on_this_computer_starts_no_chrome(data_dir: Path) -> None:
    with on_this_computer(data_dir) as service:
        ticket = service.post("/screen/ticket", json={"task_id": "here", "wake": False})

    assert ticket.status_code == 200, ticket.text
    assert ticket.json()["ticket"]
    assert not list(data_dir.glob("tasks/*/browser-profile/DevToolsActivePort"))


def test_on_this_computer_the_mac_tunnel_websocket_is_refused(data_dir: Path) -> None:
    with (
        on_this_computer(data_dir) as service,
        pytest.raises(Exception) as closed,
        service.websocket_connect("/tunnel", headers={"Authorization": f"Bearer {KEY}"}),
    ):
        pass
    assert getattr(closed.value, "code", None) == 4403


def test_a_missing_chrome_still_starts_the_service_and_returns_424_on_browse(
    data_dir: Path, tmp_path: Path
) -> None:
    missing = tmp_path / "no-such-chrome"
    with on_this_computer(data_dir, chrome=missing) as service:
        assert service.get("/activity").status_code == 200
        opened = navigate(service, "https://93.184.215.14/")
    assert opened.status_code == 424, opened.text
