"""Atlas's Chrome on the user's own computer, shown for the user to watch."""

import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.browser_password_managers import BrowserManagers
from cloud_computer.contracts_base import task_digest
from cloud_computer.guard import USER_HAS_ATLAS_BROWSER, USER_TOOK_ATLAS_BROWSER
from cloud_computer.idle_closing import IdleClosing
from cloud_computer.keys import hash_of
from cloud_computer.screen_routes import KEEPS_WHAT_ATLAS_TYPED
from cloud_computer.this_computer import ThisComputer
from tests.conftest import KEY, PRODUCTION_BUDGET, local_proxy
from tests.page_view import ref
from tests.test_idle_browsers_close import Checks
from tests.test_this_computer import TASK, hosted, navigate, on_this_computer
from tests.test_this_computer_window import (
    chrome_is_running,
    chrome_launches,
    close_the_window_as_the_user_does,
    holder,
    quit_chrome_as_its_last_window_closes,
    until,
)

KEEPS_RENDERING = (
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
)


def test_show_opens_the_tasks_chrome_in_a_window_and_atlas_keeps_working_in_it(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    url = f"{pages}/pricing.html"
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, url).status_code == 200

        shown = service.post("/screen/show", json={"task_id": "here"})

        assert shown.status_code == 200, shown.text
        assert shown.json()["holder"] == "atlas"
        window = chrome_launches(launches)[-1].split()
        assert "--headless=new" not in window
        assert all(flag in window for flag in KEEPS_RENDERING), (
            "A minimised window would stop rendering the page Atlas works on."
        )
        worked = service.post("/browser/snapshot", json=TASK)
        assert worked.status_code == 200, worked.text
        assert worked.json()["url"] == url
        assert len(chrome_launches(launches)) == 2, "Atlas's step moved off the shown window."
        assert holder(service, "here") == "atlas"


@pytest.mark.parametrize(
    "close_the_window",
    [close_the_window_as_the_user_does, quit_chrome_as_its_last_window_closes],
)
def test_closing_a_watched_window_hides_it_and_atlas_carries_on_hidden(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    launches: Path,
    a_screen: None,
    close_the_window: Callable[[Path, str], None],
) -> None:
    url = f"{pages}/pricing.html"
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, url).status_code == 200
        assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200

        close_the_window(data_dir, "here")

        until(lambda: not chrome_is_running(data_dir, "here"))
        assert not chrome_is_running(data_dir, "here"), "The closed window's Chrome kept running."
        assert holder(service, "here") == "atlas"
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert again.json()["url"] == url
        assert "--headless=new" in chrome_launches(launches)[-1].split()


def test_take_over_of_a_watched_window_gives_the_user_that_window(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200

        taken = service.post("/screen/take-over", json={"task_id": "here"})

        assert taken.status_code == 200, taken.text
        assert taken.json()["holder"] == "rep"
        assert len(chrome_launches(launches)) == 2, "Take over opened a second window."
        assert chrome_is_running(data_dir, "here")


def test_a_web_step_while_the_user_holds_atlass_browser_names_hand_back(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

        refused = service.post("/browser/snapshot", json=TASK)

    assert refused.status_code == 409, refused.text
    assert refused.json() == {"error": USER_HAS_ATLAS_BROWSER}
    assert "press Hand back in Atlas's browser pane" in USER_HAS_ATLAS_BROWSER


def test_a_task_the_user_still_held_when_the_service_stopped_is_atlass_again_as_it_starts(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    url = f"{pages}/pricing.html"
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, url).status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200

    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert holder(service, "here") == "atlas", "A hold outlived the window that showed it."
        again = navigate(service, url)

        assert again.status_code == 200, again.text
        assert "--headless=new" in chrome_launches(launches)[-1].split()


def test_show_on_a_cloud_computer_is_refused_and_moves_nothing(data_dir: Path) -> None:
    with hosted(data_dir) as service:
        shown = service.post("/screen/show", json={"task_id": "here"})

        assert shown.status_code == 409, shown.text
        assert holder(service, "here") == "atlas"


def test_a_window_the_user_closed_keeps_what_they_did_in_their_password_manager(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved: list[bool] = []
    save = BrowserManagers.save

    async def recorded(managers: BrowserManagers, *, theirs: bool) -> None:
        saved.append(theirs)
        await save(managers, theirs=theirs)

    monkeypatch.setattr(BrowserManagers, "save", recorded)
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200
        saved.clear()

        close_the_window_as_the_user_does(data_dir, "here")

        until(lambda: holder(service, "here") == "atlas")
        assert holder(service, "here") == "atlas"
    assert True in saved, "The user's work in their password manager wasn't kept."


def test_show_waits_while_a_send_is_held_on_the_page_and_the_send_still_goes(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        snapshot = str(navigate(service, f"{pages}/inmail.html").json()["snapshot"])
        for field, text in (("Subject", "Q3 numbers"), ("Message", "The numbers are in.")):
            typed = service.post(
                "/browser/type",
                json={**TASK, "ref": ref(snapshot, "textbox", field), "text": text},
            )
            assert typed.status_code == 200, typed.text
        parked = service.post(
            "/browser/park", json={**TASK, "ref": ref(snapshot, "button", "Send")}
        )
        assert parked.status_code == 200, parked.text

        shown = service.post("/screen/show", json={"task_id": "here"})

        assert shown.status_code == 409, shown.text
        assert shown.json() == {"error": KEEPS_WHAT_ATLAS_TYPED}
        assert len(chrome_launches(launches)) == 1, "Show restarted the page Atlas filled."
        service.post("/browser/release", json=TASK)
        sent = service.post(
            "/parked/send", json={"parked_id": parked.json()["parked_id"], "task_id": "here"}
        )
        assert sent.status_code == 200, sent.text
        assert sent.json()["outcome"] == "sent", sent.json()


def test_show_waiting_for_the_tasks_step_leaves_other_tasks_browsing(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    other = {"session_id": "there", "task_id": "there", "trigger": "chat"}
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert navigate(service, f"{pages}/pricing.html", other).status_code == 200
        never = {**TASK, "text": "Words this page never shows", "timeout": 4}
        with ThreadPoolExecutor(max_workers=2) as both:
            waiting = both.submit(service.post, "/browser/wait", json=never)
            time.sleep(0.5)
            shown = both.submit(service.post, "/screen/show", json={"task_id": "here"})
            time.sleep(0.5)
            started = time.monotonic()
            read = service.post("/browser/snapshot", json=other)
            took = time.monotonic() - started
            assert waiting.result().status_code in (200, 408)
            assert shown.result().status_code == 200

    assert read.status_code == 200, read.text
    assert took < 1.5, f"Another chat's step waited {took:.1f} s behind Show."


def test_a_watched_window_hides_once_its_run_lets_go_of_the_browser(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    checks = Checks()
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        this_computer=ThisComputer(),
        chrome=recording_chrome,
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=local_proxy(),
        idle_closing=IdleClosing(after=600, when_its_run_ends=True, between_checks=checks.between),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200
        assert chrome_is_running(data_dir, "here")

        service.post("/browser/release", json=TASK)
        checks.run()

        assert not chrome_is_running(data_dir, "here"), "A forgotten watched window stayed open."
        assert holder(service, "here") == "atlas"
        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert "--headless=new" in chrome_launches(launches)[-1].split()


def test_a_window_shown_after_its_run_ended_stays_until_a_later_run_lets_go(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    checks = Checks()
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        this_computer=ThisComputer(),
        chrome=recording_chrome,
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=local_proxy(),
        idle_closing=IdleClosing(after=600, when_its_run_ends=True, between_checks=checks.between),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        service.post("/browser/release", json=TASK)
        assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200

        checks.run()

        assert chrome_is_running(data_dir, "here"), "A window the user just showed was closed."
        assert "--headless=new" not in chrome_launches(launches)[-1].split()

        assert service.post("/browser/snapshot", json=TASK).status_code == 200
        service.post("/browser/release", json=TASK)
        checks.run()

        assert not chrome_is_running(data_dir, "here")


def test_a_chrome_an_earlier_service_left_running_quits_before_its_task_is_given_back(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    url = f"{pages}/pricing.html"
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, url).status_code == 200
        assert service.post("/screen/take-over", json={"task_id": "here"}).status_code == 200
    profile = data_dir / "tasks" / task_digest("here") / "browser-profile"
    port_file = profile / "DevToolsActivePort"
    port_file.unlink(missing_ok=True)
    left_over = subprocess.Popen(
        [
            str(recording_chrome),
            f"--user-data-dir={profile}",
            "--remote-debugging-port=0",
            "--headless=new",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        until(lambda: port_file.is_file() and len(port_file.read_text().splitlines()) == 2)

        with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
            assert left_over.wait(timeout=15) is not None
            assert holder(service, "here") == "atlas"
            again = navigate(service, url)

        assert again.status_code == 200, again.text
    finally:
        left_over.kill()


def test_a_step_under_way_as_the_user_takes_over_names_hand_back(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        never = {**TASK, "text": "Words this page never shows", "timeout": 6}
        with ThreadPoolExecutor(max_workers=1) as stepping:
            waiting = stepping.submit(service.post, "/browser/wait", json=never)
            time.sleep(1.0)
            taken = service.post("/screen/take-over", json={"task_id": "here"})
            dropped = waiting.result()

    assert taken.status_code == 200, taken.text
    assert dropped.status_code == 409, dropped.text
    assert dropped.json() == {"error": USER_TOOK_ATLAS_BROWSER}
    assert "press Hand back in Atlas's browser pane" in USER_TOOK_ATLAS_BROWSER


@pytest.mark.parametrize(
    "close_the_window",
    [close_the_window_as_the_user_does, quit_chrome_as_its_last_window_closes],
)
def test_the_control_read_says_whether_the_window_is_open(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    a_screen: None,
    close_the_window: Callable[[Path, str], None],
) -> None:
    def shown() -> bool:
        return bool(
            service.get("/screen/control", params={"task_id": "here"}).json().get("shown", False)
        )

    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/pricing.html").status_code == 200
        assert not shown()
        assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200
        assert shown()

        close_the_window(data_dir, "here")

        until(lambda: not shown())
        assert not shown(), "The service still says the closed window is open."
