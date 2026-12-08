"""Show Atlas's browser (#258's watch-only window) and a Hand back from a window the user took
over restart the task's Chrome between a window and headless: the tab's form and scroll come
along, never a password or what a private fill typed, and Hand back starts it headless again at
once. A Chrome the idle check closed starts again with its form the same way."""

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import local_proxy
from tests.page_view import ref
from tests.test_atlas_chrome_screen import Status, watching
from tests.test_idle_browsers_close import Checks, Machine, task
from tests.test_this_computer import TASK, navigate, on_this_computer
from tests.test_this_computer_gives_memory_back import on_this_computer as with_runs_ending
from tests.test_this_computer_window import (
    chrome_is_running,
    chrome_launches,
    in_the_page,
    quit_chrome_as_its_last_window_closes,
    take_over_in_a_window,
    until,
)

SHOW = {"task_id": "here"}


def type_in(
    service: TestClient,
    snapshot: str,
    name: str,
    text: str,
    asker: dict[str, object] | dict[str, str] = TASK,
) -> None:
    typed = service.post(
        "/browser/type", json={**asker, "ref": ref(snapshot, "textbox", name), "text": text}
    )
    assert typed.status_code == 200, typed.text


def users_own_typing(
    data_dir: Path, field: str, text: str, *, visible: bool = False, task_id: str = "here"
) -> None:
    typed = in_the_page(
        data_dir,
        task_id,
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

        assert service.post("/screen/show", json=SHOW).status_code == 200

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
        assert take_over_in_a_window(service).status_code == 200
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
        shown = take_over_in_a_window(service, "done")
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

        assert service.post("/screen/show", json=SHOW).status_code == 200

        in_the_window = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('email').value, document.getElementById('password').value]",
            visible=True,
        )
        assert in_the_window == ["lee@acme.com", ""]


def test_hand_back_from_a_window_leaves_what_a_private_fill_typed_behind(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        opened = navigate(service, f"{pages}/private-kinds.html")
        type_in(service, opened.json()["snapshot"], "Notes", "Call Lee on Monday")
        assert service.post("/screen/show", json=SHOW).status_code == 200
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
        refused = service.post("/screen/show", json=SHOW)
        assert refused.status_code == 409, "Show reloaded a page holding a private fill's value."
        assert service.post("/screen/take-over", json=SHOW).status_code == 200

        skipped = service.post("/screen/hand-back", json={**SHOW, "declined": True})
        assert skipped.status_code == 200, skipped.text

        started_again = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('notes').value, document.getElementById('search').value]",
        )
        assert started_again == ["Call Lee on Monday", ""]


def closed_by_the_idle_check(
    service: TestClient, checks: Checks, data_dir: Path, asker: dict[str, object]
) -> None:
    assert service.post("/browser/release", json=asker).status_code == 200
    checks.run()
    task_id = str(asker["task_id"])
    assert not chrome_is_running(data_dir, task_id), "The idle check left the task's Chrome open."


def test_a_form_left_when_the_idle_check_closed_its_chrome_is_back_for_the_next_message(
    data_dir: Path, pages: str
) -> None:
    done, checks = task("done"), Checks()
    with with_runs_ending(data_dir, Machine(), checks) as service:
        opened = service.post("/browser/navigate", json={**done, "url": f"{pages}/form.html"})
        assert opened.status_code == 200, opened.text
        type_in(service, opened.json()["snapshot"], "Name", "Dana", done)
        closed_by_the_idle_check(service, checks, data_dir, done)

        again = service.post("/browser/snapshot", json=done)

        assert again.status_code == 200, again.text
        assert '"Name" = "Dana"' in again.json()["snapshot"], again.text


def test_a_password_stays_behind_when_the_idle_check_closes_its_chrome(
    data_dir: Path, pages: str
) -> None:
    done, checks = task("done"), Checks()
    with with_runs_ending(data_dir, Machine(), checks) as service:
        opened = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/private-login.html"}
        )
        assert opened.status_code == 200, opened.text
        type_in(service, opened.json()["snapshot"], "Email", "lee@acme.com", done)
        users_own_typing(data_dir, "password", "typed-by-the-user-4417", task_id="done")
        closed_by_the_idle_check(service, checks, data_dir, done)

        assert service.post("/browser/snapshot", json=done).status_code == 200
        started_again = in_the_page(
            data_dir,
            "done",
            "[document.getElementById('email').value, document.getElementById('password').value]",
        )
        assert started_again == ["lee@acme.com", ""]


def test_what_a_private_fill_typed_stays_behind_when_the_idle_check_closes_its_chrome(
    data_dir: Path, pages: str
) -> None:
    done, checks = task("done"), Checks()
    with with_runs_ending(data_dir, Machine(), checks) as service:
        opened = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/private-kinds.html"}
        )
        assert opened.status_code == 200, opened.text
        type_in(service, opened.json()["snapshot"], "Notes", "Call Lee on Monday", done)
        filled = service.post(
            "/browser/fill-private",
            json={
                **done,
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
        closed_by_the_idle_check(service, checks, data_dir, done)

        assert service.post("/browser/snapshot", json=done).status_code == 200
        started_again = in_the_page(
            data_dir,
            "done",
            "[document.getElementById('notes').value, document.getElementById('search').value]",
        )
        assert started_again == ["Call Lee on Monday", ""]


def test_a_number_a_private_fill_typed_stays_behind_though_the_page_grouped_it(
    data_dir: Path, pages: str
) -> None:
    done, checks = task("done"), Checks()
    with with_runs_ending(data_dir, Machine(), checks) as service:
        opened = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/private-masked.html"}
        )
        assert opened.status_code == 200, opened.text
        type_in(service, opened.json()["snapshot"], "Notes", "Call Lee on Monday", done)
        filled = service.post(
            "/browser/fill-private",
            json={
                **done,
                "origin": pages,
                "fields": [
                    {
                        "id": "member",
                        "kind": "plain",
                        "target": {"label": "Member number"},
                        "value": "441722901185",
                    }
                ],
                "submit_after_fill": False,
            },
        )
        assert filled.status_code == 200, filled.text
        grouped = in_the_page(data_dir, "done", "document.getElementById('member').value")
        assert grouped == "4417 2290 1185"
        closed_by_the_idle_check(service, checks, data_dir, done)

        again = service.post("/browser/snapshot", json=done)

        assert again.status_code == 200, again.text
        assert "4417" not in again.json()["snapshot"], again.text
        assert '"Notes" = "Call Lee on Monday"' in again.json()["snapshot"], again.text


def test_show_keeps_atlas_holding_and_carries_the_form_into_its_window(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        opened = navigate(service, f"{pages}/form.html")
        type_in(service, opened.json()["snapshot"], "Name", "Dana")

        shown = service.post("/screen/show", json=SHOW)

        assert shown.status_code == 200, shown.text
        assert shown.json()["holder"] == "atlas"
        typed = in_the_page(data_dir, "here", "document.getElementById('name').value", visible=True)
        assert typed == "Dana"
        assert len(chrome_launches(launches)) == 2


def test_closing_a_watched_window_with_the_pane_open_keeps_what_atlas_typed_when_chrome_quits(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/form.html").status_code == 200
        with watching(service) as viewer:
            assert service.post("/screen/show", json=SHOW).status_code == 200
            viewer.until(Status, lambda status: status.window)
            shown_page = service.post("/browser/snapshot", json=TASK)
            assert shown_page.status_code == 200, shown_page.text
            type_in(service, shown_page.json()["snapshot"], "Name", "Dana")
            time.sleep(3.0)

            quit_chrome_as_its_last_window_closes(data_dir, "here")

            viewer.until(Status, lambda status: status.chrome == "live" and not status.window)
            again = service.post("/browser/snapshot", json=TASK)
            assert again.status_code == 200, again.text
            assert '"Name" = "Dana"' in again.json()["snapshot"], again.text
            assert in_the_page(data_dir, "here", "document.getElementById('name').value") == "Dana"


def test_closing_a_watched_window_with_no_pane_keeps_what_atlas_typed_for_the_next_step(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/form.html").status_code == 200
        assert service.post("/screen/show", json=SHOW).status_code == 200
        shown_page = service.post("/browser/snapshot", json=TASK)
        assert shown_page.status_code == 200, shown_page.text
        type_in(service, shown_page.json()["snapshot"], "Name", "Dana")
        time.sleep(3.0)

        quit_chrome_as_its_last_window_closes(data_dir, "here")
        until(lambda: not chrome_is_running(data_dir, "here"))

        again = service.post("/browser/snapshot", json=TASK)
        assert again.status_code == 200, again.text
        assert '"Name" = "Dana"' in again.json()["snapshot"], again.text


def test_closing_a_watched_window_when_chrome_quits_leaves_what_a_private_fill_typed_behind(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/private-kinds.html").status_code == 200
        assert service.post("/screen/show", json=SHOW).status_code == 200
        shown_page = service.post("/browser/snapshot", json=TASK)
        assert shown_page.status_code == 200, shown_page.text
        type_in(service, shown_page.json()["snapshot"], "Notes", "Call Lee on Monday")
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
        time.sleep(3.0)

        quit_chrome_as_its_last_window_closes(data_dir, "here")
        until(lambda: not chrome_is_running(data_dir, "here"))

        assert service.post("/browser/snapshot", json=TASK).status_code == 200
        started_again = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('notes').value, document.getElementById('search').value]",
        )
        assert started_again == ["Call Lee on Monday", ""]
