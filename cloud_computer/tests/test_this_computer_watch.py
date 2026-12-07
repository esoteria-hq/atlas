"""Atlas's Chrome on the user's own computer, shown for the user to watch: Show opens the task's
Chrome in a window while Atlas keeps working in it, closing that window only hides it, and the
browser is the user's only by their Take over."""

from collections.abc import Callable
from pathlib import Path

import pytest

from cloud_computer.browser_password_managers import BrowserManagers
from cloud_computer.guard import USER_HAS_ATLAS_BROWSER
from tests.conftest import local_proxy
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
