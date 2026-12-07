"""Atlas's Chrome on the user's own computer (`serve --this-computer`): headless, saying no
"Headless" in its user agent, browsing only public sites (and private ones when allowed), serving
only the browser's routes, and shown in a window of its own while the user holds Take over."""

import asyncio
import contextlib
import json
import re
import shlex
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import httpx
import pytest
import uvicorn
import websockets
from fastapi.testclient import TestClient
from httpx2 import Response

import cloud_computer.app as app_module
import cloud_computer.browser_proxy as browser_proxy
from cloud_computer.app import create_app
from cloud_computer.browser_proxy import BrowserProxy, Upstream
from cloud_computer.browsers import Browsers
from cloud_computer.chrome import ATLAS_TABS, find_chrome, reduced_user_agent
from cloud_computer.cli import main
from cloud_computer.contracts_base import task_digest
from cloud_computer.keys import hash_of
from cloud_computer.routes import ROUTES
from cloud_computer.this_computer import (
    NO_SCREEN,
    NOT_THE_BROWSERS,
    ONLY_BROWSES,
    ThisComputer,
    chrome_cant_start,
)
from tests.conftest import KEY, PRODUCTION_BUDGET, local_proxy
from tests.test_browser_process_recovery import kill_task_chrome

TASK = {"session_id": "here", "task_id": "here", "trigger": "chat"}


def on_this_computer(
    data_dir: Path,
    here: ThisComputer | None = None,
    *,
    proxy: BrowserProxy | None = None,
    chrome: Path | None = None,
) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        this_computer=here or ThisComputer(),
        chrome=chrome,
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=proxy,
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


@pytest.fixture
def launches(tmp_path: Path) -> Path:
    return tmp_path / "chrome-launches.txt"


@pytest.fixture
def recording_chrome(tmp_path: Path, launches: Path) -> Path:
    wrapper = tmp_path / "recording-chrome"
    chrome = shlex.quote(str(find_chrome()))
    wrapper.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> {shlex.quote(str(launches))}\n'
        'case " $* " in *" --headless=new "*) ;; *) set -- --headless=new "$@" ;; esac\n'
        "unset DISPLAY\n"
        f'exec {chrome} "$@"\n'
    )
    wrapper.chmod(0o700)
    return wrapper


@pytest.fixture
def a_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISPLAY", ":0")


def chrome_launches(launches: Path) -> list[str]:
    return [line for line in launches.read_text().splitlines() if "--user-data-dir=" in line]


def profile_of(arguments: str) -> str:
    found = re.search(r"--user-data-dir=(\S+)", arguments)
    assert found, arguments
    return found.group(1)


def page_seen(pages: str, signal: str) -> bool:
    return httpx.get(f"{pages}/page-signals/{signal}").text == "visited"


def forget_seen(pages: str, signal: str) -> None:
    assert httpx.post(f"{pages}/page-signals/{signal}").status_code == 204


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

    assert opened.status_code == 424, opened.text
    assert opened.json() == {
        "error": (
            "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here. "
            "Running Atlas's install command again starts its Chrome once and says what to fix."
        )
    }


def test_on_a_mac_the_refusal_promises_nothing_of_the_installer_which_never_starts_chrome() -> None:
    assert chrome_cant_start("darwin") == (
        "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here."
    )
    assert chrome_cant_start("linux").endswith("starts its Chrome once and says what to fix.")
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


def test_there_is_no_screen_stream_on_this_computer(data_dir: Path) -> None:
    with on_this_computer(data_dir) as service:
        ticket = service.post("/screen/ticket", json={"task_id": "here"})

    assert ticket.status_code == 503
    assert "ticket" not in ticket.json()


def test_take_over_shows_the_tasks_chrome_on_its_page_and_hand_back_hides_it(
    data_dir: Path,
    pages: str,
    page_signal: str,
    recording_chrome: Path,
    launches: Path,
    a_screen: None,
) -> None:
    url = f"{pages}/pricing.html?visit_signal={page_signal}"
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, url).status_code == 200
        [working] = chrome_launches(launches)
        assert "--headless=new" in working.split()
        forget_seen(pages, page_signal)

        taken = service.post("/screen/take-over", json={"task_id": "here"})

        assert taken.status_code == 200, taken.text
        assert taken.json()["holder"] == "rep"
        shown = chrome_launches(launches)[-1]
        assert len(chrome_launches(launches)) == 2
        assert "--headless=new" not in shown.split()
        assert profile_of(shown) == profile_of(working)
        assert page_seen(pages, page_signal), "The shown Chrome didn't open the task's page."

        handed = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handed.status_code == 200, handed.text
        assert handed.json()["holder"] == "atlas"
        assert not chrome_is_running(data_dir, "here")
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert again.json()["url"] == url
        hidden = chrome_launches(launches)[-1]
        assert len(chrome_launches(launches)) == 3
        assert "--headless=new" in hidden.split()
        assert profile_of(hidden) == profile_of(working)


def close_the_window_as_the_user_does(data_dir: Path, task_id: str) -> None:
    port, _ = devtools_port(data_dir, task_id)
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as listed:
        pages = [each["id"] for each in json.load(listed) if each["type"] == "page"]
    assert pages, "The shown Chrome had no page to close."
    for page in pages:
        with urlopen(f"http://127.0.0.1:{port}/json/close/{page}", timeout=5):
            pass


def quit_chrome_as_its_last_window_closes(data_dir: Path, task_id: str) -> None:
    """On Linux and Windows, Chrome quits once the user closes its last window."""
    port, route = devtools_port(data_dir, task_id)

    async def quit_it() -> None:
        async with websockets.connect(f"ws://127.0.0.1:{port}{route}") as socket:
            await socket.send(json.dumps({"id": 1, "method": "Browser.close"}))
            with contextlib.suppress(websockets.ConnectionClosed):
                await socket.recv()

    asyncio.run(quit_it())


@pytest.mark.parametrize(
    "close_the_window",
    [close_the_window_as_the_user_does, quit_chrome_as_its_last_window_closes],
)
def test_closing_the_shown_window_hands_the_task_back_and_closes_its_chrome(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    launches: Path,
    a_screen: None,
    close_the_window: Callable[[Path, str], None],
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

        close_the_window(data_dir, "here")

        until(
            lambda: holder(service, "here") == "atlas" and not chrome_is_running(data_dir, "here")
        )
        assert service.get("/screen/control", params={"task_id": "here"}).json()["holder"] == (
            "atlas"
        ), "Closing the window left the task in the user's hands."
        assert not chrome_is_running(data_dir, "here"), "The closed window's Chrome kept running."
        assert len(chrome_launches(launches)) == 2

        handed = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handed.status_code == 200, handed.text
        assert handed.json()["holder"] == "atlas"
        assert len(chrome_launches(launches)) == 2, "A Hand back after the close started a Chrome."
        assert not chrome_is_running(data_dir, "here")
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert "--headless=new" in chrome_launches(launches)[-1].split()


def test_a_closed_window_whose_hand_back_fails_still_leaves_atlas_holding_the_task(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fails(_browsers: Browsers, _task_id: str | None) -> None:
        raise RuntimeError("The window wouldn't close.")

    monkeypatch.setattr(Browsers, "hide", fails)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

        quit_chrome_as_its_last_window_closes(data_dir, "here")

        until(lambda: holder(service, "here") == "atlas")
        assert service.get("/screen/control", params={"task_id": "here"}).json()["holder"] == (
            "atlas"
        ), "A failed hand back left the task in the user's hands."
    assert any("The window wouldn't close." in str(each.exc_info) for each in caplog.records)


@pytest.mark.parametrize(
    "close_the_window",
    [close_the_window_as_the_user_does, quit_chrome_as_its_last_window_closes],
)
def test_a_take_over_pressed_while_a_closed_window_is_handed_back_leaves_the_user_holding_one(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
    close_the_window: Callable[[Path, str], None],
) -> None:
    hiding, let_go = threading.Event(), threading.Event()
    hide = Browsers.hide

    async def held(browsers: Browsers, task_id: str | None) -> None:
        if not hiding.is_set():
            hiding.set()
            await asyncio.to_thread(let_go.wait, 60)
        await hide(browsers, task_id)

    monkeypatch.setattr(Browsers, "hide", held)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200
        close_the_window(data_dir, "here")
        assert hiding.wait(30), "The closed window was never handed back."

        taken: list[Response] = []
        again = threading.Thread(
            target=lambda: taken.append(service.post("/screen/take-over", json={"task_id": "here"}))
        )
        again.start()
        time.sleep(1)
        let_go.set()
        again.join(60)
        time.sleep(1)

        assert taken and taken[0].status_code == 200, taken
        assert holder(service, "here") == "rep", (
            "The closed window's hand back undid the Take over."
        )
        assert chrome_is_running(data_dir, "here"), "The new Take over shows no window."


def test_a_closed_windows_hand_back_heard_after_a_new_take_over_leaves_that_window_alone(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    let_go = threading.Event()
    when_closed = Browsers._hand_back_when_closed  # pyright: ignore[reportPrivateUsage] - the test holds the closed window's hand back back

    def late(browsers: Browsers, browser: Any, task_id: str | None) -> None:
        handing = browsers.hand_back_on_close
        assert handing is not None

        async def after_the_take_over(*heard: Any) -> None:
            await asyncio.to_thread(let_go.wait, 60)
            await handing(*heard)

        browsers.hand_back_on_close = after_the_take_over
        try:
            when_closed(browsers, browser, task_id)
        finally:
            browsers.hand_back_on_close = handing

    monkeypatch.setattr(Browsers, "_hand_back_when_closed", late)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200
        quit_chrome_as_its_last_window_closes(data_dir, "here")
        until(lambda: not chrome_is_running(data_dir, "here"))

        taken = service.post("/screen/take-over", json={"task_id": "here"})
        let_go.set()
        time.sleep(2)

        assert taken.status_code == 200, taken.text
        assert holder(service, "here") == "rep", (
            "The closed window's hand back undid the Take over."
        )
        assert chrome_is_running(data_dir, "here"), (
            "The closed window's hand back closed the new one."
        )


def until(check: Callable[[], bool], seconds: float = 30) -> None:
    """Return once `check` holds or `seconds` passed; the caller asserts what it waited for."""
    deadline = time.monotonic() + seconds
    while not check() and time.monotonic() < deadline:
        time.sleep(0.2)


def holder(service: TestClient, task_id: str) -> str:
    """Who holds `task_id`'s mouse and keyboard, as the service says."""
    return service.get("/screen/control", params={"task_id": task_id}).json()["holder"]


def test_atlass_tabs_asks_chrome_for_tab_groups_alone() -> None:
    manifest = json.loads((ATLAS_TABS / "manifest.json").read_text())

    assert manifest["permissions"] == ["tabGroups"]
    assert "host_permissions" not in manifest


def tab_groups(data_dir: Path, task_id: str, first: str = "") -> list[dict[str, Any]]:
    """Each tab's window, group and its title and colour, read once every tab is grouped (or 15 s
    passed) and only through the extension that keeps them, which runs `first` before."""
    port, route = devtools_port(data_dir, task_id)

    async def read() -> list[dict[str, Any]]:
        async with websockets.connect(f"ws://127.0.0.1:{port}{route}", max_size=None) as socket:
            asked = 0

            async def call(
                method: str, params: dict[str, object], session: str = ""
            ) -> dict[str, Any]:
                nonlocal asked
                asked += 1
                await socket.send(
                    json.dumps(
                        {"id": asked, "method": method, "params": params}
                        | ({"sessionId": session} if session else {})
                    )
                )
                while (answer := json.loads(await socket.recv())).get("id") != asked:
                    pass
                return answer.get("result", {})

            deadline = time.monotonic() + 15
            workers: list[dict[str, Any]] = []
            while not workers and time.monotonic() < deadline:
                targets: list[dict[str, Any]] = (await call("Target.getTargets", {}))["targetInfos"]
                workers = [
                    each
                    for each in targets
                    if each["type"] == "service_worker" and each["url"].endswith("/background.js")
                ]
                await asyncio.sleep(0 if workers else 0.2)
            assert workers, "No extension marks the shown Chrome's tabs."
            attached = await call(
                "Target.attachToTarget", {"targetId": workers[0]["targetId"], "flatten": True}
            )
            session: str = attached["sessionId"]

            async def evaluate(expression: str) -> Any:
                said = await call(
                    "Runtime.evaluate",
                    {"expression": expression, "awaitPromise": True, "returnByValue": True},
                    session,
                )
                return said["result"].get("value")

            if first:
                await evaluate(first)
            tabs: list[dict[str, Any]] = []
            while time.monotonic() < deadline:
                tabs = await evaluate(
                    "Promise.all([chrome.tabs.query({}), chrome.tabGroups.query({})])"
                    ".then(([tabs, groups]) => tabs.map((tab) => ({window: tab.windowId, group:"
                    " tab.groupId, ...(({title, color}) => ({title: title ?? null, color}))"
                    "(groups.find((g) => g.id === tab.groupId) || {})})))"
                )
                if tabs and all(tab["title"] for tab in tabs):
                    return tabs
                await asyncio.sleep(0.2)
            return tabs

    return asyncio.run(read())


def test_the_shown_chromes_tabs_sit_in_a_group_named_atlas(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

        tabs = tab_groups(data_dir, "here")

    assert tabs, "The shown Chrome has no tab."
    assert {tab["title"] for tab in tabs} == {"Atlas"}, tabs
    assert {tab["color"] for tab in tabs} == {"blue"}, tabs


def test_two_tabs_opened_at_once_in_the_shown_chrome_share_one_atlas_group(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

        tabs = tab_groups(
            data_dir,
            "here",
            first="chrome.windows.create({url: ['about:blank', 'about:blank']}).then(() => 0)",
        )

    windows = {tab["window"] for tab in tabs}
    assert len(windows) == 2, tabs
    assert {tab["title"] for tab in tabs} == {"Atlas"}, tabs
    for window in windows:
        assert len({tab["group"] for tab in tabs if tab["window"] == window}) == 1, tabs


def test_taking_over_a_task_with_no_chrome_open_shows_one(
    data_dir: Path, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        taken = service.post("/screen/take-over", json={"task_id": "here"})

        assert taken.status_code == 200, taken.text
        [shown] = chrome_launches(launches)
        assert "--headless=new" not in shown.split()


def test_a_sign_in_made_in_the_shown_chrome_reaches_later_headless_ones(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/saved-sign-in.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200
        users_own_navigation(data_dir, "here", f"{pages}/saved-sign-in.html?sign-in")

        assert service.post("/screen/hand-back", json={"task_id": "here"}).status_code == 200
        later = navigate(
            service,
            f"{pages}/saved-sign-in.html",
            {"session_id": "later", "task_id": "later", "trigger": "chat"},
        )

    assert later.status_code == 200, later.text
    assert "Cookie: signed in as Dana" in later.json()["snapshot"], later.text
    assert "Token: signed in as Dana" in later.json()["snapshot"], later.text


def test_hand_back_after_the_user_closed_the_shown_chrome(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    url = f"{pages}/pricing.html"
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, url).status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200
        kill_task_chrome(data_dir, "here")

        handed = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handed.status_code == 200, handed.text
        assert handed.json()["holder"] == "atlas"
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert again.json()["url"] == url
        assert "--headless=new" in chrome_launches(launches)[-1].split()


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac always has a screen")
def test_take_over_on_linux_with_no_screen_says_so_and_takes_nothing(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200

        taken = service.post("/screen/take-over", json={"task_id": "here"})

        assert taken.status_code == 409
        assert taken.json() == {"error": NO_SCREEN}
        assert service.get("/screen/control", params={"task_id": "here"}).json()["holder"] == (
            "atlas"
        )
        assert service.post("/browser/snapshot", json=TASK).status_code == 200
    assert NO_SCREEN == "This computer has no screen to show Atlas's browser on."


def chrome_is_running(data_dir: Path, task_id: str) -> bool:
    if not (profile_folder(data_dir, task_id) / "DevToolsActivePort").is_file():
        return False
    port, _ = devtools_port(data_dir, task_id)
    try:
        with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2):
            return True
    except OSError:
        return False


def profile_folder(data_dir: Path, task_id: str) -> Path:
    return data_dir / "tasks" / task_digest(task_id) / "browser-profile"


def devtools_port(data_dir: Path, task_id: str) -> tuple[str, str]:
    """The task's Chrome's remote-control port, and its browser-wide socket's path there."""
    port, route = (profile_folder(data_dir, task_id) / "DevToolsActivePort").read_text().split()
    return port, route


def users_own_navigation(data_dir: Path, task_id: str, url: str) -> None:
    port, _ = devtools_port(data_dir, task_id)
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as listed:
        page = next(each for each in json.load(listed) if each["type"] == "page")

    async def go() -> None:
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as socket:
            await socket.send(
                json.dumps({"id": 1, "method": "Page.navigate", "params": {"url": url}})
            )
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                await socket.send(
                    json.dumps(
                        {
                            "id": 2,
                            "method": "Runtime.evaluate",
                            "params": {"expression": "document.readyState + ' ' + document.cookie"},
                        }
                    )
                )
                while (answer := json.loads(await socket.recv())).get("id") != 2:
                    pass
                said = str(answer.get("result", {}).get("result", {}).get("value", ""))
                if said.startswith("complete") and "saved_session=dana" in said:
                    return
                await asyncio.sleep(0.1)
            raise AssertionError("The user's page didn't sign in.")

    asyncio.run(go())
