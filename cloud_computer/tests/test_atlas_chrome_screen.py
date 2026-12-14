"""The Screen of Atlas's Chrome on the user's own computer: the page in front, live, through the
same ticket and `/screen` socket a cloud computer's Screen uses, followed across tabs, popups and
Chrome starting again; the user's input reaches the page only while they hold the task, as sharp as
the pane, and Hand back gives Atlas its own pixel ratio on the tab the user left
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md)."""

import asyncio
import io
import json
import logging
import queue
import threading
import time
from collections.abc import Callable, Generator
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import pytest
from anyio import EndOfStream
from cdp_use import CDPClient
from fastapi.testclient import TestClient
from PIL import Image
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from cloud_computer.page_screen_frames import (
    ALT,
    CTRL,
    Copied,
    Copy,
    CrispFrame,
    FromViewer,
    Key,
    PageFrame,
    Pointer,
    Status,
    Text,
    ToViewer,
    View,
    decode_to_viewer,
    encode,
)
from cloud_computer.page_screen_lens import PageLens
from tests.conftest import KEY, local_proxy
from tests.test_browser_process_recovery import kill_task_chrome
from tests.test_idle_browsers_close import MINUTE, Checks, Machine, closed, task
from tests.test_private_fill import OWNER, fill, opened
from tests.test_this_computer import TASK, navigate, on_this_computer
from tests.test_this_computer_gives_memory_back import on_this_computer as with_runs_ending
from tests.test_this_computer_window import (
    chrome_launches,
    close_the_window_as_the_user_does,
    holder,
    in_the_page,
    quit_chrome_as_its_last_window_closes,
    take_over_in_a_window,
    users_own_navigation,
)

KEY_HEADER = {"Authorization": f"Bearer {KEY}"}
PANE = View(width=900, height=600, scale=2, keys="pc")
LAYOUT = "innerWidth + 'x' + innerHeight + '@' + devicePixelRatio"


class Watching:
    def __init__(self, socket: WebSocketTestSession) -> None:
        self._socket = socket
        self._got: queue.Queue[ToViewer | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            while True:
                if (message := decode_to_viewer(self._socket.receive_bytes())) is not None:
                    if isinstance(message, PageFrame | CrispFrame):
                        self.latest = message
                    self._got.put(message)
        except (WebSocketDisconnect, EndOfStream, CancelledError):
            self._got.put(None)

    latest: PageFrame | CrispFrame | None = None

    def send(self, message: FromViewer) -> None:
        self._socket.send_bytes(encode(message))

    def until[T: ToViewer](
        self, kind: type[T], wanted: Callable[[T], bool] = lambda _: True, seconds: float = 20
    ) -> T:
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            try:
                message = self._got.get(timeout=left)
            except queue.Empty:
                break
            assert message is not None, "The service closed the Screen."
            if isinstance(message, kind) and wanted(message):
                return message
        raise AssertionError(f"No {kind.__name__} as wanted came in {seconds} s.")

    def painted(self, colour: str, seconds: float = 20) -> PageFrame | CrispFrame:
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            try:
                message = self._got.get(timeout=left)
            except queue.Empty:
                break
            assert message is not None, "The service closed the Screen."
            if isinstance(message, PageFrame | CrispFrame) and paint_of(message) == colour:
                return message
        raise AssertionError(f"No frame painted {colour} came in {seconds} s.")

    def nothing_but_frames(self, seconds: float) -> None:
        with pytest.raises(AssertionError, match="No"):
            self.until(Copied, seconds=seconds)


@contextmanager
def watching(service: TestClient, task_id: str = "here", view: View = PANE) -> Generator[Watching]:
    ticket = service.post("/screen/ticket", json={"task_id": task_id, "wake": False})
    assert ticket.status_code == 200, ticket.text
    with service.websocket_connect(
        f"/screen?ticket={ticket.json()['ticket']}", headers=KEY_HEADER
    ) as socket:
        viewer = Watching(socket)
        viewer.send(view)
        yield viewer


def paint_of(frame: PageFrame | CrispFrame) -> str:
    raw = frame.jpeg if isinstance(frame, PageFrame) else frame.png
    picture = Image.open(io.BytesIO(raw)).convert("RGB")
    red, green, blue = cast(
        tuple[int, int, int], picture.getpixel((picture.width - 4, picture.height - 4))
    )
    named = {"red": (red, green, blue), "green": (green, red, blue), "blue": (blue, red, green)}
    return next(
        (name for name, (it, a, b) in named.items() if it > 100 and a < 90 and b < 90), "other"
    )


def picture_size(frame: PageFrame | CrispFrame) -> tuple[int, int]:
    raw = frame.jpeg if isinstance(frame, PageFrame) else frame.png
    return Image.open(io.BytesIO(raw)).size


def layout_becomes(data_dir: Path, task_id: str, wanted: str) -> None:
    deadline = time.monotonic() + 10
    while (seen := in_the_page(data_dir, task_id, LAYOUT, visible=True)) != wanted:
        assert time.monotonic() < deadline, f"The page is laid out at {seen}, not {wanted}."
        time.sleep(0.1)


def press_on(viewer: Watching, data_dir: Path, task_id: str, element: str) -> None:
    where = in_the_page(
        data_dir,
        task_id,
        f"(() => {{ const box = {element}.getBoundingClientRect(); return JSON.stringify(["
        "(box.left + box.width / 2) / innerWidth, (box.top + box.height / 2) / innerHeight,"
        " innerWidth / innerHeight]) })()",
        visible=True,
    )
    x, y, width_over_height = cast(list[float], json.loads(str(where)))
    frame = pictured_at(viewer, width_over_height)
    for action in ("down", "up"):
        viewer.send(Pointer(frame.seq, x, y, action, "left", 1, 0, 0, 0))


def pictured_at(viewer: Watching, width_over_height: float) -> PageFrame | CrispFrame:
    deadline = time.monotonic() + 10
    while (frame := viewer.latest) is None or abs(_shape_of(frame) - width_over_height) > 0.02:
        assert time.monotonic() < deadline, "No picture showed the page as it is laid out."
        time.sleep(0.05)
    return frame


def pictured_again(viewer: Watching, after: PageFrame | CrispFrame) -> PageFrame | CrispFrame:
    deadline = time.monotonic() + 10
    while (frame := viewer.latest) is None or frame.seq <= after.seq:
        assert time.monotonic() < deadline, "No picture came for the page's new layout."
        time.sleep(0.05)
    return frame


def _shape_of(frame: PageFrame | CrispFrame) -> float:
    width, height = picture_size(frame)
    return width / height


def typed(viewer: Watching, letter: str) -> None:
    for action in ("down", "up"):
        viewer.send(Key(action, letter, f"Key{letter.upper()}", ord(letter.upper()), 0, False, 0))


def field_becomes(data_dir: Path, task_id: str, wanted: str) -> None:
    deadline = time.monotonic() + 10
    expression = "document.getElementById('field').value"
    while (seen := in_the_page(data_dir, task_id, expression, visible=True)) != wanted:
        assert time.monotonic() < deadline, f"The field holds {seen!r}, not {wanted!r}."
        time.sleep(0.1)


def take_over(service: TestClient, task_id: str = "here") -> None:
    taken = service.post("/screen/take-over", json={"task_id": task_id})
    assert taken.status_code == 200, taken.text


def hand_back(service: TestClient, task_id: str = "here") -> None:
    handed = service.post("/screen/hand-back", json={"task_id": task_id})
    assert handed.status_code == 200, handed.text


def test_the_screen_streams_the_tasks_page_on_this_computer(data_dir: Path, pages: str) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?paint=green").status_code == 200

        with watching(service) as viewer:
            assert viewer.until(Status) == Status(chrome="live", window=False)
            viewer.painted("green")
            frame = pictured_at(viewer, PANE.width / PANE.height)

    assert paint_of(frame) == "green"
    width, height = picture_size(frame)
    assert width <= PANE.width * PANE.scale and height <= PANE.height * PANE.scale


def test_a_screen_opened_before_chrome_runs_lights_up_when_it_starts(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service, watching(service) as viewer:
        assert viewer.until(Status) == Status(chrome="closed", window=False)

        assert navigate(service, f"{pages}/painted.html?paint=green").status_code == 200

        assert viewer.until(Status) == Status(chrome="live", window=False)
        viewer.painted("green")


def test_the_screen_follows_chrome_when_it_dies_and_starts_again(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer:
            viewer.painted("red")

            kill_task_chrome(data_dir, "here")

            assert viewer.until(Status).chrome == "closed"
            assert navigate(service, f"{pages}/painted.html?paint=green").status_code == 200
            assert viewer.until(Status).chrome == "live"
            viewer.painted("green")


def test_a_watched_chrome_outlasts_its_runs_end_until_10_idle_minutes(
    data_dir: Path, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    machine, checks = Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks) as service:
        for name in ("watched", "unwatched"):
            opened_page = service.post(
                "/browser/navigate", json={**task(name), "url": f"{pages}/painted.html?paint=red"}
            )
            assert opened_page.status_code == 200, opened_page.text
        with watching(service, "watched") as viewer:
            viewer.painted("red")
            for name in ("watched", "unwatched"):
                assert service.post("/browser/release", json=task(name)).status_code == 200

            checks.run()
            assert closed(caplog) == ["unwatched"]

            machine.now += 9 * MINUTE
            checks.run()
            assert closed(caplog) == ["unwatched"]

            machine.now += 2 * MINUTE
            checks.run()
            assert closed(caplog) == ["unwatched", "watched"]
            assert viewer.until(Status).chrome == "closed"


def test_a_window_shown_from_the_pane_hides_once_its_run_lets_go_and_the_pane_stays_live(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    launches: Path,
    a_screen: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    machine, checks = Machine(), Checks()
    with with_runs_ending(data_dir, machine, checks, chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer:
            viewer.painted("red")
            assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200
            viewer.until(Status, lambda status: status.window)
            assert service.post("/browser/release", json=TASK).status_code == 200

            checks.run()

            assert "--headless=new" in chrome_launches(launches)[-1].split(), (
                "A window the pane watched outlived its run."
            )
            viewer.until(Status, lambda status: status.chrome == "live" and not status.window)
            viewer.painted("red")
            users_own_navigation(data_dir, "here", f"{pages}/painted.html?paint=green")
            viewer.painted("green")

            machine.now += 11 * MINUTE
            checks.run()
            assert closed(caplog) == ["here"], "The pane kept a hidden Chrome past its idle time."


@pytest.mark.parametrize(
    "close_the_window",
    [close_the_window_as_the_user_does, quit_chrome_as_its_last_window_closes],
)
def test_closing_a_watched_window_leaves_the_pane_live_on_a_hidden_chrome(
    data_dir: Path,
    pages: str,
    recording_chrome: Path,
    launches: Path,
    a_screen: None,
    close_the_window: Callable[[Path, str], None],
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer:
            viewer.painted("red")
            assert service.post("/screen/show", json={"task_id": "here"}).status_code == 200
            viewer.until(Status, lambda status: status.window)

            close_the_window(data_dir, "here")

            viewer.until(Status, lambda status: status.chrome == "live" and not status.window)
            assert "--headless=new" in chrome_launches(launches)[-1].split()
            assert holder(service, "here") == "atlas"
            viewer.painted("red")
            users_own_navigation(data_dir, "here", f"{pages}/painted.html?paint=green")
            viewer.painted("green")


def test_hand_back_with_the_pane_open_keeps_what_the_user_typed_for_the_next_run(
    data_dir: Path, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    done, machine, checks = task("done"), Machine(), Checks()
    with (
        with_runs_ending(data_dir, machine, checks) as service,
        watching(service, "done") as viewer,
    ):
        opened_page = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/painted.html"}
        )
        assert opened_page.status_code == 200, opened_page.text
        assert service.post("/browser/release", json=done).status_code == 200
        checks.run()
        take_over(service, "done")
        layout_becomes(data_dir, "done", "900x600@1.5")
        in_the_page(data_dir, "done", "field.focus()", visible=True)
        viewer.send(Text("Dana"))
        field_becomes(data_dir, "done", "Dana")

        hand_back(service, "done")
        checks.run()
        again = service.post("/browser/snapshot", json=done)

    assert closed(caplog) == []
    assert again.status_code == 200, again.text
    assert '"Field" = "Dana"' in again.json()["snapshot"], again.text


def test_the_screen_shows_atlas_tab_in_a_chrome_started_again_on_its_last_page(
    data_dir: Path, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    done, machine, checks = task("done"), Machine(), Checks()
    with (
        with_runs_ending(data_dir, machine, checks) as service,
        watching(service, "done") as viewer,
    ):
        red = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/painted.html?paint=red"}
        )
        assert red.status_code == 200, red.text
        viewer.painted("red")
        assert service.post("/browser/release", json=done).status_code == 200
        machine.now += 10 * MINUTE
        checks.run()
        assert closed(caplog) == ["done"]
        assert viewer.until(Status).chrome == "closed"

        green = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/painted.html?paint=green"}
        )

        assert green.status_code == 200, green.text
        assert viewer.until(Status).chrome == "live"
        viewer.painted("green")


def test_hand_back_from_a_window_streams_its_chrome_started_again_hidden(
    data_dir: Path, pages: str, recording_chrome: Path, launches: Path, a_screen: None
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy(), chrome=recording_chrome) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer, ThreadPoolExecutor(max_workers=1) as aside:
            viewer.painted("red")
            assert take_over_in_a_window(service).status_code == 200
            viewer.until(Status, lambda status: status.window)

            handed = aside.submit(service.post, "/screen/hand-back", json={"task_id": "here"})

            assert handed.result(timeout=30).status_code == 200, "Hand back never answered."
            assert holder(service, "here") == "atlas"
            assert "--headless=new" in chrome_launches(launches)[-1].split()
            viewer.until(Status, lambda status: status.chrome == "live" and not status.window)
            viewer.painted("red")
            green = navigate(service, f"{pages}/painted.html?paint=green")
            assert green.status_code == 200, green.text
            viewer.painted("green")


def test_the_screen_follows_the_tab_atlas_switches_to(data_dir: Path, pages: str) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer:
            viewer.painted("red")

            green = service.post(
                "/browser/navigate",
                json={**TASK, "url": f"{pages}/painted.html?paint=green", "new_tab": True},
            )
            assert green.status_code == 200, green.text
            viewer.painted("green")

            back = service.post("/browser/tabs", json={**TASK, "action": "switch", "tab": 1})
            assert back.status_code == 200, back.text
            viewer.painted("red")


def test_input_reaches_the_page_only_while_the_user_holds_it(data_dir: Path, pages: str) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            layout_becomes(data_dir, "here", "900x600@1")
            press_on(viewer, data_dir, "here", "field")
            typed(viewer, "a")
            viewer.send(Text("bc"))
            viewer.send(Copy(cut=False))
            viewer.nothing_but_frames(1.0)
            field_becomes(data_dir, "here", "")

            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")
            press_on(viewer, data_dir, "here", "field")
            typed(viewer, "a")
            viewer.send(Text("bc"))

            field_becomes(data_dir, "here", "abc")


def test_altgr_from_a_windows_pane_types_its_character(data_dir: Path, pages: str) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")
            press_on(viewer, data_dir, "here", "field")
            for character, code, key_code in (("@", "KeyQ", 81), ("€", "KeyE", 69)):
                for action in ("down", "up"):
                    viewer.send(Key(action, character, code, key_code, CTRL | ALT, False, 0))

            field_becomes(data_dir, "here", "@€")


def test_held_the_page_is_as_sharp_as_the_pane_and_hand_back_gives_atlas_its_pixel_ratio(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        atlas_layout = in_the_page(data_dir, "here", LAYOUT)
        sharp = View(width=900, height=600, scale=3, keys="pc")
        with watching(service, view=sharp) as viewer:
            viewer.painted("red")
            layout_becomes(data_dir, "here", "900x600@1")

            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")
            viewer.send(View(width=500, height=400, scale=2, keys="pc"))
            layout_becomes(data_dir, "here", "768x614@1.5")

            hand_back(service)

            assert in_the_page(data_dir, "here", LAYOUT) == "768x614@1"
            assert service.post("/browser/snapshot", json=TASK).status_code == 200
            assert in_the_page(data_dir, "here", LAYOUT) == "768x614@1"

        layout_becomes(data_dir, "here", str(atlas_layout))


@pytest.mark.parametrize(
    "failing_method",
    ["Emulation.clearDeviceMetricsOverride", "Emulation.setDeviceMetricsOverride"],
)
def test_a_failed_hand_back_fit_is_retried_and_restores_atlas_pixel_ratio(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch, failing_method: str
) -> None:
    send_raw = CDPClient.send_raw
    fail_once = [True]

    async def flaky_send(
        self: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if method == failing_method and fail_once[0]:
            fail_once[0] = False
            raise TimeoutError("transient CDP failure during Hand back fit")
        return await send_raw(self, method, params, session_id=session_id)

    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        atlas_layout = in_the_page(data_dir, "here", LAYOUT)
        with watching(service) as viewer:
            viewer.painted("red")
            layout_becomes(data_dir, "here", "900x600@1")

            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")

            monkeypatch.setattr(CDPClient, "send_raw", flaky_send)
            hand_back(service)

            layout_becomes(data_dir, "here", "900x600@1")
            assert not fail_once[0], f"{failing_method} was never exercised during Hand back."

        layout_becomes(data_dir, "here", str(atlas_layout))


def test_every_take_over_and_hand_back_pictures_the_unchanging_page_at_its_new_layout(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            viewer.painted("red")
            layout_becomes(data_dir, "here", "900x600@1")
            frame = pictured_at(viewer, PANE.width / PANE.height)
            for _ in range(40):
                take_over(service)
                layout_becomes(data_dir, "here", "900x600@1.5")
                frame = pictured_again(viewer, frame)
                hand_back(service)
                layout_becomes(data_dir, "here", "900x600@1")
                frame = pictured_again(viewer, frame)


def test_a_popup_the_user_opens_shows_and_atlas_carries_on_in_the_tab_they_left(
    data_dir: Path, pages: str
) -> None:
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer:
            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")

            press_on(viewer, data_dir, "here", "popup")
            viewer.painted("blue")
            in_the_page(data_dir, "here", "window.close()", visible=True)
            viewer.painted("red")
            press_on(viewer, data_dir, "here", "popup")
            viewer.painted("blue")

            hand_back(service)
            again = service.post("/browser/snapshot", json=TASK)

    assert again.status_code == 200, again.text
    assert again.json()["url"] == f"{pages}/painted.html?paint=blue"


def test_a_crisp_frame_from_a_previous_tab_is_never_sent_after_a_popup_opens(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    capturing = threading.Event()
    release = threading.Event()
    captured_once = False
    orig_capture = PageLens.capture_crisp

    async def held_capture(self: PageLens) -> bytes | None:
        nonlocal captured_once
        png = await orig_capture(self)
        if not captured_once and png is not None:
            captured_once = True
            capturing.set()
            await asyncio.to_thread(release.wait, 10)
        return png

    monkeypatch.setattr(PageLens, "capture_crisp", held_capture)
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html?paint=red").status_code == 200
        with watching(service) as viewer:
            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")
            assert capturing.wait(10)

            press_on(viewer, data_dir, "here", "popup")
            viewer.painted("blue")
            release.set()

            crisp = viewer.until(CrispFrame, seconds=10)
            assert paint_of(crisp) == "blue"


def test_text_goes_in_at_the_caret_and_copy_reads_the_selection_but_never_a_password(
    data_dir: Path, pages: str
) -> None:
    def copied(viewer: Watching, *, cut: bool = False) -> str:
        viewer.send(Copy(cut=cut))
        return viewer.until(Copied).text

    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")
            press_on(viewer, data_dir, "here", "field")
            viewer.send(Text("Dana Scully"))
            field_becomes(data_dir, "here", "Dana Scully")

            in_the_page(data_dir, "here", "field.setSelectionRange(5, 11)", visible=True)
            assert copied(viewer, cut=True) == "Scully"
            field_becomes(data_dir, "here", "Dana ")

            in_the_page(
                data_dir,
                "here",
                "secret.value = 'hunter22'; secret.focus(); secret.select()",
                visible=True,
            )
            assert copied(viewer) == ""

            in_the_page(
                data_dir,
                "here",
                "secret.blur(); getSelection().selectAllChildren(words)",
                visible=True,
            )
            assert copied(viewer, cut=True) == "Copy these words"
            assert in_the_page(data_dir, "here", "words.textContent", visible=True) == (
                "Copy these words"
            )


def test_copied_text_hides_what_a_private_fill_typed(data_dir: Path, pages: str) -> None:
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
            take_over(service, OWNER["task_id"])
            in_the_page(
                data_dir,
                OWNER["task_id"],
                "document.activeElement.blur(); getSelection().selectAllChildren(echo)",
                visible=True,
            )

            viewer.send(Copy(cut=False))
            text = viewer.until(Copied).text

    assert text == "Paying with [hidden]"
