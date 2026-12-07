"""Atlas's Chrome on the user's own computer taken over by the user: Take over keeps it running as
it is, Show Atlas's Chrome (`window`) opens the task's Chrome in a window of its own, its tabs in a
group named Atlas, and Hand back or the user closing that window gives it back to Atlas."""

import asyncio
import contextlib
import json
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import httpx
import pytest
import websockets
from fastapi.testclient import TestClient
from httpx2 import Response

import cloud_computer.screen_routes as screen_routes
from cloud_computer.browser import Browser
from cloud_computer.browser_errors import RepTookOver
from cloud_computer.browsers import Browsers
from cloud_computer.chrome import ATLAS_TABS
from cloud_computer.contracts_base import task_digest
from cloud_computer.screen_routes import UNCHECKED_ON_HAND_BACK
from cloud_computer.this_computer import (
    NO_SCREEN,
)
from tests.conftest import local_proxy
from tests.page_view import ref
from tests.test_browser_process_recovery import kill_task_chrome
from tests.test_idle_browsers_close import Checks, Machine, task
from tests.test_this_computer import TASK, navigate, on_this_computer, page_seen
from tests.test_this_computer_gives_memory_back import on_this_computer as with_runs_ending


def chrome_launches(launches: Path) -> list[str]:
    return [line for line in launches.read_text().splitlines() if "--user-data-dir=" in line]


def profile_of(arguments: str) -> str:
    found = re.search(r"--user-data-dir=(\S+)", arguments)
    assert found, arguments
    return found.group(1)


def forget_seen(pages: str, signal: str) -> None:
    assert httpx.post(f"{pages}/page-signals/{signal}").status_code == 204


SHOW = {"task_id": "here", "window": True}


def test_show_atlas_chrome_opens_a_window_on_the_tasks_page_and_hand_back_closes_it(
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

        taken = service.post("/screen/take-over", json=SHOW)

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
        assert chrome_is_running(data_dir, "here"), "Hand back left the task's Chrome closed."
        hidden = chrome_launches(launches)[-1]
        assert len(chrome_launches(launches)) == 3
        assert "--headless=new" in hidden.split()
        assert profile_of(hidden) == profile_of(working)
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert again.json()["url"] == url
        assert len(chrome_launches(launches)) == 3


def type_in(service: TestClient, snapshot: str, name: str, text: str) -> None:
    typed = service.post(
        "/browser/type", json={**TASK, "ref": ref(snapshot, "textbox", name), "text": text}
    )
    assert typed.status_code == 200, typed.text


def users_own_typing(data_dir: Path, field: str, text: str, *, visible: bool = False) -> None:
    """The user types `text` into the field with id `field` of the task's page."""
    typed = in_the_page(
        data_dir,
        "here",
        f"""(() => {{
            const field = document.getElementById({json.dumps(field)});
            field.value = {json.dumps(text)};
            field.dispatchEvent(new Event("input", {{bubbles: true}}));
            return field.value;
        }})()""",
        visible=visible,
    )
    assert typed == text


def test_show_atlas_chrome_keeps_the_form_and_where_the_page_was_scrolled(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        opened = navigate(service, f"{pages}/form.html")
        type_in(service, opened.json()["snapshot"], "Name", "Dana")
        in_the_page(
            data_dir, "here", "document.getElementById('plan').value = 'Team'; scrollTo(0, 1200)"
        )

        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        in_the_window = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('name').value, document.getElementById('plan').value,"
            " scrollY]",
            visible=True,
        )
        assert in_the_window == ["Dana", "Team", 1200]


def test_hand_back_from_the_window_starts_atlas_chrome_again_with_what_the_user_typed(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/form.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200
        users_own_typing(data_dir, "name", "Lee", visible=True)

        handed = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handed.status_code == 200, handed.text
        assert chrome_is_running(data_dir, "here"), "Hand back left the task's Chrome closed."
        assert "--headless=new" in chrome_launches(launches)[-1].split()
        assert in_the_page(data_dir, "here", "document.getElementById('name').value") == "Lee"
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert '"Name" = "Lee"' in again.json()["snapshot"], again.text


def test_a_chrome_hand_back_started_again_closes_when_its_run_has_ended(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    done, checks = task("done"), Checks()
    with with_runs_ending(data_dir, Machine(), checks, chrome=recording_chrome) as service:
        opened = service.post("/browser/navigate", json={**done, "url": f"{pages}/form.html"})
        assert opened.status_code == 200, opened.text
        assert service.post("/browser/release", json=done).status_code == 200
        shown = service.post("/screen/take-over", json={"task_id": "done", "window": True})
        assert shown.status_code == 200, shown.text
        assert service.post("/screen/hand-back", json={"task_id": "done"}).status_code == 200
        assert chrome_is_running(data_dir, "done")

        checks.run()

        assert not chrome_is_running(data_dir, "done"), "Nothing watched it, yet it stayed open."


def test_show_atlas_chrome_leaves_a_password_behind(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        opened = navigate(service, f"{pages}/private-login.html")
        type_in(service, opened.json()["snapshot"], "Email", "lee@acme.com")
        users_own_typing(data_dir, "password", "typed-by-the-user-4417")

        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        in_the_window = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('email').value, document.getElementById('password').value]",
            visible=True,
        )
        assert in_the_window == ["lee@acme.com", ""]


def test_show_atlas_chrome_leaves_what_a_private_fill_typed_behind(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        opened = navigate(service, f"{pages}/private-kinds.html")
        type_in(service, opened.json()["snapshot"], "Notes", "Call Lee on Monday")
        filled = service.post(
            "/browser/fill-private",
            json={
                **TASK,
                "origin": pages,
                "fields": [
                    {
                        "id": "query",
                        "kind": "plain",
                        "target": {"label": "Search"},
                        "value": "acme-4417",
                    }
                ],
                "submit_after_fill": False,
            },
        )
        assert filled.status_code == 200, filled.text
        assert [each["status"] for each in filled.json()["fields"]] == ["filled"]

        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        in_the_window = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('notes').value, document.getElementById('search').value]",
            visible=True,
        )
        assert in_the_window == ["Call Lee on Monday", ""]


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
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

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
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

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
        assert service.post("/screen/take-over", json=SHOW).status_code == 200
        close_the_window(data_dir, "here")
        assert hiding.wait(30), "The closed window was never handed back."

        taken: list[Response] = []
        again = threading.Thread(
            target=lambda: taken.append(service.post("/screen/take-over", json=SHOW))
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


def test_a_hand_back_whose_page_check_fails_says_so_in_the_users_words(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unverified(_browser: Browser) -> None:
        raise RepTookOver(
            "Atlas could not verify every frame on this page. No page content was captured. "
            "Use another public source, or Take over if human interaction is needed."
        )

    monkeypatch.setattr(Browser, "check_capture", unverified)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        handing_back = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handing_back.status_code == 409, handing_back.text
        assert handing_back.json() == {"error": UNCHECKED_ON_HAND_BACK}
        assert holder(service, "here") == "rep"


def held_close_hand_back(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[threading.Event, threading.Event, threading.Event]:
    """Each closed window's hand back, held once heard (the first event) until the test lets it
    go (the second); the third once it ended."""
    closed, let_go, handed = threading.Event(), threading.Event(), threading.Event()
    when_closed = Browsers._hand_back_when_closed  # pyright: ignore[reportPrivateUsage] - the test holds the closed window's hand back back

    def late(browsers: Browsers, browser: Any, task_id: str | None) -> None:
        handing = browsers.hand_back_on_close
        assert handing is not None

        async def held(*heard: Any) -> None:
            closed.set()
            await asyncio.to_thread(let_go.wait, 60)
            try:
                await handing(*heard)
            finally:
                handed.set()

        browsers.hand_back_on_close = held
        try:
            when_closed(browsers, browser, task_id)
        finally:
            browsers.hand_back_on_close = handing

    monkeypatch.setattr(Browsers, "_hand_back_when_closed", late)
    return closed, let_go, handed


def test_a_hand_back_after_the_user_closed_the_window_checks_no_page_though_chrome_still_runs(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked: list[str | None] = []
    check = screen_routes._holds_no_private_field  # pyright: ignore[reportPrivateUsage] - the test counts the page checks

    async def counted(service: Any, owner: Any) -> None:
        checked.append(owner.task_id)
        await check(service, owner)

    monkeypatch.setattr(screen_routes, "_holds_no_private_field", counted)
    closed, let_go, handed = held_close_hand_back(monkeypatch)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200
        close_the_window_as_the_user_does(data_dir, "here")
        assert closed.wait(30), "The closed window was never heard."

        handing_back = service.post("/screen/hand-back", json={"task_id": "here"})
        let_go.set()
        assert handed.wait(60), "The closed window's hand back never ended."

        assert handing_back.status_code == 200, handing_back.text
        assert holder(service, "here") == "atlas"
    assert checked == [], "The Hand back checked the page of a window the user closed."


@pytest.mark.parametrize(
    "close_the_window",
    [close_the_window_as_the_user_does, quit_chrome_as_its_last_window_closes],
)
def test_a_closed_windows_hand_back_heard_after_a_new_take_over_leaves_that_window_alone(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
    close_the_window: Callable[[Path, str], None],
) -> None:
    closed, let_go, handed = held_close_hand_back(monkeypatch)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200
        close_the_window(data_dir, "here")
        assert closed.wait(30), "The closed window was never heard."

        taken = service.post("/screen/take-over", json=SHOW)
        let_go.set()
        assert handed.wait(60), "The closed window's hand back never ended."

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
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        tabs = tab_groups(data_dir, "here")

    assert tabs, "The shown Chrome has no tab."
    assert {tab["title"] for tab in tabs} == {"Atlas"}, tabs
    assert {tab["color"] for tab in tabs} == {"blue"}, tabs


def test_two_tabs_opened_at_once_in_the_shown_chrome_share_one_atlas_group(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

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


def test_show_atlas_chrome_for_a_task_with_no_chrome_open_opens_one(
    data_dir: Path, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        taken = service.post("/screen/take-over", json=SHOW)

        assert taken.status_code == 200, taken.text
        [shown] = chrome_launches(launches)
        assert "--headless=new" not in shown.split()


def test_a_sign_in_made_in_the_shown_chrome_reaches_later_headless_ones(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/saved-sign-in.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200
        users_own_navigation(
            data_dir,
            "here",
            f"{pages}/saved-sign-in.html?sign-in",
            until="document.cookie.includes('saved_session=dana')",
        )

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
        assert service.post("/screen/take-over", json=SHOW).status_code == 200
        kill_task_chrome(data_dir, "here")

        handed = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handed.status_code == 200, handed.text
        assert handed.json()["holder"] == "atlas"
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert again.json()["url"] == url
        assert "--headless=new" in chrome_launches(launches)[-1].split()


def test_take_over_keeps_the_page_and_its_form_and_needs_no_screen(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    launches: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        opened = navigate(service, f"{pages}/form.html")
        name = ref(opened.json()["snapshot"], "textbox", "Name")
        typed = service.post("/browser/type", json={**TASK, "ref": name, "text": "Dana"})
        assert typed.status_code == 200, typed.text

        taken = service.post("/screen/take-over", json={"task_id": "here"})

        assert taken.status_code == 200, taken.text
        assert taken.json()["holder"] == "rep"
        assert len(chrome_launches(launches)) == 1, "Take over started Chrome again."
        assert in_the_page(data_dir, "here", "document.getElementById('name').value") == "Dana"

        handed = service.post("/screen/hand-back", json={"task_id": "here"})

        assert handed.status_code == 200, handed.text
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert '"Name" = "Dana"' in again.json()["snapshot"], again.text
        assert len(chrome_launches(launches)) == 1


def test_taking_over_a_task_with_no_chrome_open_starts_it_as_it_runs(
    data_dir: Path, recording_chrome: Path, launches: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        taken = service.post("/screen/take-over", json={"task_id": "here"})

        assert taken.status_code == 200, taken.text
        [started] = chrome_launches(launches)
        assert "--headless=new" in started.split()


def test_show_atlas_chrome_puts_the_tasks_tab_in_front(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        in_front = in_the_page(data_dir, "here", "location.href", visible=True)
        users_own_navigation(data_dir, "here", f"{pages}/next.html", visible=True)
        assert service.post("/screen/hand-back", json={"task_id": "here"}).status_code == 200
        again = service.post("/browser/snapshot", json=TASK)

    assert in_front == f"{pages}/pricing.html"
    assert again.json()["url"] == f"{pages}/next.html", "Atlas didn't carry on where the user was."


def test_every_start_of_a_tasks_chrome_has_its_page_alone_and_in_front(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
) -> None:
    done = task("done")
    url = f"{pages}/painted.html?paint=green"

    def tabs() -> tuple[object, list[str]]:
        in_front = in_the_page(data_dir, "done", "location.href", visible=True)
        return in_front, [each["url"] for each in page_targets(data_dir, "done")]

    checks = Checks()
    with with_runs_ending(data_dir, Machine(), checks, chrome=recording_chrome) as service:
        assert service.post("/browser/navigate", json={**done, "url": url}).status_code == 200
        starts = [tabs()]
        for _ in range(2):
            assert service.post("/browser/release", json=done).status_code == 200
            checks.run()
            assert service.post("/browser/snapshot", json=done).status_code == 200
            starts.append(tabs())
        shown = service.post("/screen/take-over", json={"task_id": "done", "window": True})
        assert shown.status_code == 200, shown.text
        starts.append(tabs())
        assert service.post("/screen/hand-back", json={"task_id": "done"}).status_code == 200
        assert service.post("/browser/snapshot", json=done).status_code == 200
        starts.append(tabs())

    assert starts == [(url, [url])] * 5


def test_a_task_the_user_holds_is_never_closed_to_make_room(data_dir: Path, pages: str) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), browser_limit=1) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

        other = navigate(
            service,
            f"{pages}/next.html",
            {"session_id": "other", "task_id": "other", "trigger": "chat"},
        )

        assert other.status_code == 423, other.text
        assert chrome_is_running(data_dir, "here")


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac always has a screen")
def test_show_atlas_chrome_with_no_screen_says_so_and_takes_nothing(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        taken = service.post("/screen/take-over", json=SHOW)

        assert taken.status_code == 409, taken.text
        assert taken.json() == {"error": NO_SCREEN}
        assert service.get("/screen/control", params={"task_id": "here"}).json()["holder"] == (
            "atlas"
        )
    assert NO_SCREEN == (
        "This computer has no screen to open Atlas's Chrome's window on. Take over in the "
        "Screen instead."
    )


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


def page_targets(data_dir: Path, task_id: str) -> list[dict[str, str]]:
    port, _ = devtools_port(data_dir, task_id)
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as listed:
        return [each for each in json.load(listed) if each["type"] == "page"]


async def _evaluate(socket: websockets.ClientConnection, expression: str) -> object:
    await socket.send(
        json.dumps(
            {
                "id": 1,
                "method": "Runtime.evaluate",
                "params": {"expression": expression, "returnByValue": True},
            }
        )
    )
    while (answer := json.loads(await socket.recv())).get("id") != 1:
        pass
    return answer["result"]["result"].get("value")


def _the_page(data_dir: Path, task_id: str, *, visible: bool) -> dict[str, str]:
    """The task's first page target, or with `visible` the one in front."""
    targets = page_targets(data_dir, task_id)
    if not visible:
        return targets[0]

    async def seen(target: dict[str, str]) -> bool:
        async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as socket:
            return await _evaluate(socket, "document.visibilityState") == "visible"

    [shown] = [each for each in targets if asyncio.run(seen(each))]
    return shown


def in_the_page(data_dir: Path, task_id: str, expression: str, *, visible: bool = False) -> object:
    target = _the_page(data_dir, task_id, visible=visible)

    async def ask() -> object:
        async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as socket:
            return await _evaluate(socket, expression)

    return asyncio.run(ask())


def users_own_navigation(
    data_dir: Path, task_id: str, url: str, *, visible: bool = False, until: str = "true"
) -> None:
    """The user opens `url` in the task's page (the one in front, with `visible`), and it loads
    and says `until`."""
    page = _the_page(data_dir, task_id, visible=visible)
    loaded = f"document.readyState === 'complete' && location.href === {json.dumps(url)}"

    async def go() -> None:
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as socket:
            await socket.send(
                json.dumps({"id": 0, "method": "Page.navigate", "params": {"url": url}})
            )
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if await _evaluate(socket, f"{loaded} && ({until})") is True:
                    return
                await asyncio.sleep(0.1)
            raise AssertionError(f"The user's page didn't load {url} saying {until}.")

    asyncio.run(go())
