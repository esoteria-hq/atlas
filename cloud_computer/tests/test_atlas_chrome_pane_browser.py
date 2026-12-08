"""The pane as a plain browser on Atlas's Chrome: the page laid out at the pane's size while the
user watches, but only between Atlas's steps; the tab's address and title for its bar; the bar's
back, forward, reload and address while the user holds the page; and a viewer opening a closed
Chrome on its last page
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md)."""

import asyncio
import json
import logging
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from cloud_computer.browsers import Browsers
from cloud_computer.page_screen_frames import (
    MAX_URL,
    GoRefused,
    Nav,
    PageFrame,
    PageShown,
    Status,
    View,
)
from tests.conftest import local_proxy
from tests.test_atlas_chrome_screen import (
    LAYOUT,
    Watching,
    field_becomes,
    hand_back,
    layout_becomes,
    paint_of,
    pictured_at,
    take_over,
    watching,
)
from tests.test_atlas_chrome_window_form import closed_by_the_idle_check, type_in
from tests.test_idle_browsers_close import MINUTE, Checks, Machine, closed, task
from tests.test_private_fill import OWNER, fill, opened
from tests.test_this_computer import TASK, navigate, on_this_computer
from tests.test_this_computer_gives_memory_back import on_this_computer as with_runs_ending
from tests.test_this_computer_window import chrome_is_running, in_the_page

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


def test_the_viewer_is_told_whether_the_shown_tab_can_go_back_and_forward(
    data_dir: Path, pages: str
) -> None:
    red, green = f"{pages}/painted.html?paint=red", f"{pages}/painted.html?paint=green"
    with on_this_computer(data_dir, proxy=local_proxy()) as service, watching(service) as viewer:
        take_over(service)
        blank = viewer.until(PageShown)
        assert (blank.back, blank.forward) == (False, False)

        viewer.send(Nav("go", red))
        on_red = viewer.until(PageShown, lambda page: page.url == red and page.back)
        assert (on_red.back, on_red.forward) == (True, False)

        viewer.send(Nav("go", green))
        on_green = viewer.until(PageShown, lambda page: page.url == green and page.back)
        assert (on_green.back, on_green.forward) == (True, False)

        viewer.send(Nav("back", ""))
        middle = viewer.until(
            PageShown, lambda page: page.url == red and page.back and page.forward
        )
        assert (middle.back, middle.forward) == (True, True)

        viewer.send(Nav("back", ""))
        at_start = viewer.until(
            PageShown, lambda page: page.url == blank.url and not page.back and page.forward
        )
        assert (at_start.back, at_start.forward) == (False, True)

        viewer.send(Nav("forward", ""))
        again = viewer.until(PageShown, lambda page: page.url == red and page.back and page.forward)
        assert (again.back, again.forward) == (True, True)
        hand_back(service)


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


def test_a_pane_closed_and_opened_again_during_an_atlas_step_shows_the_page_at_once(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?paint=green").status_code == 200
        atlas_layout = in_the_page(data_dir, "here", LAYOUT)
        step = threading.Thread(
            target=lambda: service.post(
                "/browser/wait", json={**TASK, "text": "Never on this page", "timeout": 10}
            )
        )
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            step.start()
            time.sleep(1)

        with watching(service) as viewer:
            viewer.until(PageFrame, lambda frame: paint_of(frame) == "green", seconds=3)
            assert step.is_alive(), "Atlas's step ended before the pane showed the page."
            step.join()
            for _ in range(10):
                assert in_the_page(data_dir, "here", LAYOUT, visible=True) == "900x600@1"
                time.sleep(0.1)

        layout_becomes(data_dir, "here", str(atlas_layout))


def test_with_no_chrome_for_the_task_nothing_waits_for_a_gap_between_atlas_steps(
    tmp_path: Path,
) -> None:
    browsers = Browsers(
        tmp_path,
        headless=True,
        chrome=None,
        give_up_after=1.0,
        wait_for_turn=1.0,
        holder_quiet_after=1.0,
        parked_for=1.0,
    )

    async def between_steps() -> bool:
        async with browsers.between_steps("never-opened", wait=False) as gap:
            return gap.free

    assert asyncio.run(between_steps())


def test_the_bar_hides_what_a_private_fill_typed(data_dir: Path, pages: str) -> None:
    number = "4242424242424242"
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        opened(service, f"{pages}/private-card.html")
        receipt = fill(
            service,
            pages,
            {
                "id": "number",
                "kind": "card_number",
                "target": {"label": "Card number"},
                "value": number,
            },
        )
        assert receipt["fields"][0]["status"] == "filled", json.dumps(receipt)
        with watching(service, OWNER["task_id"]) as viewer:
            in_the_page(
                data_dir,
                OWNER["task_id"],
                f"document.title = 'Paying with {number}';"
                f" history.replaceState(null, '', '?card={number}')",
                visible=True,
            )
            shown = viewer.until(
                PageShown, lambda page: "card=" in page.url and "Paying" in page.title
            )

    assert (shown.url, shown.title) == (
        f"{pages}/private-card.html?card=[hidden]",
        "Paying with [hidden]",
    )


def test_an_address_too_long_for_the_pane_is_cut_short_and_every_viewer_still_sees_the_page(
    data_dir: Path, pages: str
) -> None:
    green = f"{pages}/painted.html?paint=green"
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, green).status_code == 200
        with watching(service) as viewer:
            viewer.painted("green")
            in_the_page(
                data_dir,
                "here",
                "history.replaceState(null, '', location.href + '&' + 'a'.repeat(1100000))",
                visible=True,
            )
            long = viewer.until(PageShown, lambda page: "&aaa" in page.url)
        with watching(service) as again:
            again.until(PageShown, lambda page: page == long)
            again.painted("green")

    assert long.url == (green + "&" + "a" * MAX_URL)[:MAX_URL]


def stays_closed(viewer: Watching, data_dir: Path, task_id: str) -> None:
    assert viewer.until(Status) == Status(chrome="closed", window=False)
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        assert not chrome_is_running(data_dir, task_id), "A Chrome opened for the viewer."
        time.sleep(0.2)


def painted_for(service: TestClient, pages: str, asker: dict[str, object]) -> Response:
    return service.post("/browser/navigate", json={**asker, "url": f"{pages}/painted.html"})


def browsed_then_closed(
    service: TestClient, checks: Checks, data_dir: Path, pages: str, asker: dict[str, object]
) -> None:
    page = painted_for(service, pages, asker)
    assert page.status_code == 200, page.text
    closed_by_the_idle_check(service, checks, data_dir, asker)


def test_no_chrome_opens_for_a_viewer_while_memory_runs_low(data_dir: Path, pages: str) -> None:
    done, machine, checks = task("done"), Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks) as service:
        browsed_then_closed(service, checks, data_dir, pages, done)
        machine.low = True

        with watching(service, "done") as viewer:
            stays_closed(viewer, data_dir, "done")


def test_no_chrome_opens_for_a_viewer_ahead_of_a_task_waiting_for_one(
    data_dir: Path, pages: str
) -> None:
    done, queued, machine, checks = task("done"), task("queued"), Machine(), Checks()
    busy = {**task("busy"), "epoch": 1}
    with with_runs_ending(data_dir, machine, checks, browser_limit=1) as service:
        browsed_then_closed(service, checks, data_dir, pages, done)
        assert service.post("/tasks/claim", json=busy).status_code == 200
        assert painted_for(service, pages, busy).status_code == 200
        refused = painted_for(service, pages, queued)
        assert refused.status_code == 423, refused.text
        assert service.post("/tasks/delete", json=busy).status_code == 200

        with watching(service, "done") as viewer:
            stays_closed(viewer, data_dir, "done")


def test_no_chrome_opens_for_a_viewer_when_every_chrome_is_in_use(
    data_dir: Path, pages: str
) -> None:
    done, machine, checks = task("done"), Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks, browser_limit=1) as service:
        browsed_then_closed(service, checks, data_dir, pages, done)
        assert painted_for(service, pages, task("other")).status_code == 200

        with watching(service, "done") as viewer:
            stays_closed(viewer, data_dir, "done")


def test_no_chrome_opens_for_a_viewer_of_a_deleted_task(data_dir: Path, pages: str) -> None:
    done, machine, checks = task("done"), Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks) as service:
        browsed_then_closed(service, checks, data_dir, pages, done)
        assert service.post("/tasks/delete", json={**done, "epoch": 1}).status_code == 200

        with (
            watching(service, "done") as viewer,
            pytest.raises(AssertionError, match="closed the Screen"),
        ):
            viewer.until(Status)
        time.sleep(1)
        assert not chrome_is_running(data_dir, "done")


def test_no_chrome_opens_for_a_viewer_of_a_task_with_no_page_yet(data_dir: Path) -> None:
    with (
        with_runs_ending(data_dir, Machine(), Checks()) as service,
        watching(service, "fresh") as viewer,
    ):
        stays_closed(viewer, data_dir, "fresh")


@pytest.mark.parametrize("address", ["loopback", "http://10.0.0.1/", "http://169.254.169.254/"])
def test_the_bar_refuses_an_address_atlas_doesnt_open_and_the_page_stays(
    data_dir: Path, pages: str, address: str
) -> None:
    url = f"{pages}/painted.html?paint=blue" if address == "loopback" else address
    with on_this_computer(data_dir) as service, watching(service) as viewer:
        take_over(service)
        viewer.until(Status, lambda status: status.chrome == "live")
        shown = viewer.until(PageShown)
        in_the_page(
            data_dir,
            "here",
            "document.body.innerHTML = '<input id=field>'; field.value = 'Dana'",
            visible=True,
        )

        viewer.send(Nav("go", url))

        assert viewer.until(GoRefused) == GoRefused(url)
        address_stays(data_dir, shown.url, 1.5)
        field_becomes(data_dir, "here", "Dana")
        hand_back(service)


def test_a_chrome_started_again_hidden_after_a_watched_window_is_laid_out_at_the_panes_size(
    data_dir: Path, pages: str, recording_chrome: Path, a_screen: None
) -> None:
    machine, checks = Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks, chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200
            viewer.until(Status, lambda status: status.window)
            assert service.post("/browser/release", json=TASK).status_code == 200

            checks.run()

            viewer.until(Status, lambda status: status.chrome == "live" and not status.window)
            layout_becomes(data_dir, "here", "900x600@1")


def test_form_carry_preserves_contenteditable_shadow_dom_and_query_redirects(
    data_dir: Path, pages: str
) -> None:
    from cloud_computer.browser_screen import FILL_FORM_JS, READ_FORM_JS, TabForm

    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?step=1").status_code == 200
        in_the_page(
            data_dir,
            "here",
            """
            const ed = document.createElement('div');
            ed.id = 'notes';
            ed.setAttribute('contenteditable', 'true');
            ed.textContent = 'Draft note';
            document.body.appendChild(ed);
            const host = document.createElement('div');
            host.id = 'shadow-host';
            const root = host.attachShadow({ mode: 'open' });
            const inp = document.createElement('input');
            inp.id = 'inner-name';
            inp.value = 'Shadow Alice';
            root.appendChild(inp);
            document.body.appendChild(host);
            """,
        )
        raw_form = in_the_page(data_dir, "here", READ_FORM_JS)
        form = TabForm.model_validate(raw_form)
        assert any(f.tag == "contenteditable" and f.value == "Draft note" for f in form.fields)
        assert any(f.id == "inner-name" and f.value == "Shadow Alice" for f in form.fields)

        assert navigate(service, f"{pages}/painted.html?step=2").status_code == 200
        in_the_page(
            data_dir,
            "here",
            """
            const ed = document.createElement('div');
            ed.id = 'notes';
            ed.setAttribute('contenteditable', 'true');
            document.body.appendChild(ed);
            const host = document.createElement('div');
            host.id = 'shadow-host';
            const root = host.attachShadow({ mode: 'open' });
            const inp = document.createElement('input');
            inp.id = 'inner-name';
            root.appendChild(inp);
            document.body.appendChild(host);
            """,
        )
        import json

        left = in_the_page(data_dir, "here", f"({FILL_FORM_JS})({json.dumps(form.model_dump())})")
        assert left == []
        restored = in_the_page(
            data_dir,
            "here",
            "[document.getElementById('notes').textContent, "
            "document.getElementById('shadow-host').shadowRoot.getElementById('inner-name').value]",
        )
        assert restored == ["Draft note", "Shadow Alice"]


def test_page_screen_sends_crisp_png_on_settle_and_updates_cursor_on_hover(
    data_dir: Path, pages: str
) -> None:
    from cloud_computer.page_screen_frames import CrispFrame, CursorShown, Pointer

    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        in_the_page(
            data_dir,
            "here",
            """
            document.body.innerHTML =
              '<a href="#go" id="lnk" style="display:block;position:fixed;' +
              'left:0;top:0;width:300px;height:200px">Go</a>' +
              '<input id="inp" style="position:fixed;left:0;top:250px;width:300px;height:100px" />';
            """,
        )
        with watching(service) as viewer:
            crisp = viewer.until(CrispFrame)
            assert crisp.png.startswith(b"\x89PNG\r\n\x1a\n")
            take_over(service)
            viewer.send(Pointer(crisp.seq, 0.1, 0.1, "move", "none", 0, 0, 0, 0))
            assert viewer.until(CursorShown, lambda c: c.cursor == "pointer")
            time.sleep(0.1)
            viewer.send(Pointer(crisp.seq, 0.1, 0.5, "move", "none", 0, 0, 0, 0))
            assert viewer.until(CursorShown, lambda c: c.cursor == "text")
            hand_back(service)


def test_pane_file_upload_attaches_to_input_and_downloads_stream_back(
    data_dir: Path, pages: str
) -> None:
    from cloud_computer.page_screen_frames import (
        DownloadData,
        DownloadRequest,
        DownloadsShown,
        FileUpload,
    )

    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        in_the_page(
            data_dir,
            "here",
            """
            document.body.innerHTML =
              '<input id="up" type="file" />' +
              '<a id="dl" download="hello.txt" ' +
              'href="data:text/plain;base64,aGVsbG8td29ybGQ=">DL</a>';
            """,
        )
        with watching(service) as viewer:
            viewer.until(Status, lambda status: status.chrome == "live")
            take_over(service)

            viewer.send(FileUpload("notes.txt", b"uploaded-from-pane"))
            deadline = time.monotonic() + 5.0
            attached: object = []
            while time.monotonic() < deadline:
                found = in_the_page(
                    data_dir,
                    "here",
                    "(() => { const f = document.getElementById('up').files[0]; "
                    "return f ? [f.name, f.size] : []; })()",
                )
                if found == ["notes.txt", 18]:
                    attached = found
                    break
                time.sleep(0.05)
            assert attached == ["notes.txt", 18]

            in_the_page(data_dir, "here", "document.getElementById('dl').click()")
            shown = viewer.until(
                DownloadsShown,
                lambda d: any(row.state == "completed" for row in d.downloads),
            )
            completed = next(row for row in shown.downloads if row.state == "completed")
            viewer.send(DownloadRequest(completed.id))
            payload = viewer.until(DownloadData, lambda d: d.id == completed.id)
            assert payload.name.startswith("hello")
            assert payload.data == b"hello-world"
            hand_back(service)


def test_page_screen_reports_media_state_and_toggles_mute(data_dir: Path, pages: str) -> None:
    from cloud_computer.page_screen_frames import MediaAction, MediaShown

    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        in_the_page(
            data_dir,
            "here",
            "document.body.innerHTML = '<audio id=\"a\" controls></audio>';",
        )
        with watching(service) as viewer:
            first = viewer.until(MediaShown, lambda m: m.has_media)
            assert first.muted is False
            take_over(service)
            viewer.send(MediaAction("toggle_mute"))
            muted = viewer.until(MediaShown, lambda m: m.has_media and m.muted)
            assert muted.muted is True
            viewer.send(MediaAction("toggle_mute"))
            unmuted = viewer.until(MediaShown, lambda m: m.has_media and not m.muted)
            assert unmuted.muted is False
            hand_back(service)
