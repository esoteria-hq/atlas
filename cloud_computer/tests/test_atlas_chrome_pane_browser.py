"""The pane as a plain browser on Atlas's Chrome: the page laid out at the pane's size while the
user watches, but only between Atlas's steps; the tab's address and title for its bar; the bar's
back, forward, reload and address while the user holds the page; and a viewer opening a closed
Chrome on its last page
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md)."""

import logging
import threading
import time
from pathlib import Path

import pytest

from cloud_computer.page_screen_frames import Nav, PageShown, Status, View
from tests.conftest import local_proxy
from tests.test_atlas_chrome_screen import (
    LAYOUT,
    field_becomes,
    hand_back,
    layout_becomes,
    pictured_at,
    take_over,
    watching,
)
from tests.test_atlas_chrome_window_form import closed_by_the_idle_check, type_in
from tests.test_idle_browsers_close import MINUTE, Checks, Machine, closed, task
from tests.test_this_computer import TASK, navigate, on_this_computer
from tests.test_this_computer_gives_memory_back import on_this_computer as with_runs_ending
from tests.test_this_computer_window import in_the_page

LOOKER = {**TASK, "epoch": 1}


def address_stays(data_dir: Path, url: str, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        assert in_the_page(data_dir, "here", "location.href", visible=True) == url
        time.sleep(0.1)


def test_watching_lays_the_page_out_at_the_panes_size_and_atlas_gets_its_own_back_after(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        atlas_layout = in_the_page(data_dir, "here", LAYOUT)
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            pictured_at(viewer, 900 / 600)
            viewer.send(View(width=500, height=400, scale=2, keys="pc"))
            layout_becomes(data_dir, "here", "768x614@1")

        layout_becomes(data_dir, "here", str(atlas_layout))


def test_the_pane_changes_the_layout_only_between_atlas_steps(data_dir: Path, pages: str) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            waited: list[int] = []
            step = threading.Thread(
                target=lambda: waited.append(
                    service.post(
                        "/browser/wait", json={**TASK, "text": "Never on this page", "timeout": 4}
                    ).status_code
                )
            )
            step.start()
            time.sleep(1)

            viewer.send(View(width=1000, height=700, scale=1, keys="pc"))
            for _ in range(15):
                assert in_the_page(data_dir, "here", LAYOUT, visible=True) == "900x600@1"
                time.sleep(0.1)
            step.join()
            assert waited and waited[0] != 500, waited
            layout_becomes(data_dir, "here", "1000x700@1")


def test_the_viewer_is_told_the_shown_tabs_address_and_title(data_dir: Path, pages: str) -> None:
    red, green = f"{pages}/painted.html?paint=red", f"{pages}/painted.html?paint=green"
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, red).status_code == 200
        with watching(service) as viewer:
            assert viewer.until(PageShown, lambda page: page.url == red).title == "Painted"

            assert navigate(service, green).status_code == 200

            viewer.until(PageShown, lambda page: page.url == green)


def test_the_bar_moves_the_page_only_while_the_user_holds_it(data_dir: Path, pages: str) -> None:
    red, green = f"{pages}/painted.html?paint=red", f"{pages}/painted.html?paint=green"
    blue = f"{pages}/painted.html?paint=blue"
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, red).status_code == 200
        assert navigate(service, green).status_code == 200
        with watching(service) as viewer:
            viewer.painted("green")
            viewer.send(Nav("back", ""))
            viewer.send(Nav("go", blue))
            address_stays(data_dir, green, 1.5)

            take_over(service)
            viewer.send(Nav("back", ""))
            viewer.painted("red")
            viewer.send(Nav("forward", ""))
            viewer.painted("green")
            in_the_page(data_dir, "here", "window.before = 1", visible=True)
            viewer.send(Nav("reload", ""))
            field_reloaded = "window.before === undefined && document.readyState === 'complete'"
            deadline = time.monotonic() + 10
            while in_the_page(data_dir, "here", field_reloaded, visible=True) is not True:
                assert time.monotonic() < deadline, "Reload left the page as it was."
                time.sleep(0.1)
            viewer.send(Nav("go", blue))
            viewer.painted("blue")

            for refused in (
                "javascript:document.body.style.background='green'",
                "file:///etc/hostname",
                "chrome://version",
                f"http://someone:secret@{pages.removeprefix('http://')}/painted.html",
                "painted.html",
            ):
                viewer.send(Nav("go", refused))
            address_stays(data_dir, blue, 1.5)
            hand_back(service)


def test_a_viewer_opens_a_closed_tasks_chrome_on_its_page_and_form(
    data_dir: Path, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    done, machine, checks = task("done"), Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks) as service:
        green = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/painted.html?paint=green"}
        )
        assert green.status_code == 200, green.text
        type_in(service, green.json()["snapshot"], "Field", "Dana", done)
        closed_by_the_idle_check(service, checks, data_dir, done)

        with watching(service, "done") as viewer:
            assert viewer.until(Status, lambda status: status.chrome == "live")
            viewer.painted("green")
            field_becomes(data_dir, "done", "Dana")
            machine.now += 9 * MINUTE
            checks.run()
            assert closed(caplog) == ["done"]
            machine.now += 2 * MINUTE
            checks.run()
            assert closed(caplog) == ["done", "done"]


def test_a_pixel_target_seen_before_the_pane_changed_the_layout_is_looked_at_again_not_used(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert service.post("/tasks/claim", json=LOOKER).status_code == 200
        opened = service.post("/browser/navigate", json={**LOOKER, "url": f"{pages}/canvas.html"})
        assert opened.status_code == 200, opened.text
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            observed = service.post("/browser/observe", json=LOOKER)
            assert observed.status_code == 200, observed.text
            assert observed.json()["width"] == 900

            viewer.send(View(width=1000, height=700, scale=2, keys="pc"))
            layout_becomes(data_dir, "here", "1000x700@1")
            target = {
                **LOOKER,
                "observation_id": observed.json()["observation_id"],
                "x": 80,
                "y": 70,
            }
            stale = service.post("/browser/pixel-evidence", json=target)
            again = service.post("/browser/observe", json=LOOKER)

    assert stale.status_code == 409, stale.text
    assert "LocatePageTarget" in stale.json()["error"]
    assert again.status_code == 200, again.text
    assert again.json()["width"] == 1000


@pytest.mark.parametrize("attempt", range(6))
def test_a_viewer_leaving_as_the_layout_changes_still_gives_atlas_its_own(
    data_dir: Path, pages: str, attempt: int
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        atlas_layout = in_the_page(data_dir, "here", LAYOUT)
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            viewer.send(View(width=500, height=400, scale=2, keys="pc"))
            time.sleep(0.05 * attempt)

        layout_becomes(data_dir, "here", str(atlas_layout))
