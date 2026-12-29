"""The Screen's crisp pictures leave the user's presses and the page's layout alone: Chrome scales a
page that has a pixel ratio of its own while it takes one, then lays it out as it was before."""

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cloud_computer.page_screen_frames import Pointer
from cloud_computer.page_screen_lens import Fit, PageLens, Sight
from tests.conftest import local_proxy
from tests.fake_lens import FakeBrowser, RecordingCDPClient
from tests.test_atlas_chrome_screen import (
    PANE,
    layout_becomes,
    pictured_at,
    take_over,
    watching,
)
from tests.test_this_computer import navigate, on_this_computer
from tests.test_this_computer_window import in_the_page

HELD = Sight(tab="tab-1", fit=Fit(900, 600, 1.5), focused=True, picture=(1350, 900))
HANDED_BACK = Sight(tab="tab-1", fit=Fit(900, 600, 1.0), focused=False, picture=(1350, 900))


class SlowPictures(RecordingCDPClient):
    def __init__(self) -> None:
        super().__init__()
        self.taking, self.taken = asyncio.Event(), asyncio.Event()

    async def send_raw(
        self, method: str, params: Any | None = None, session_id: str | None = None
    ) -> dict[str, Any]:
        answer = await super().send_raw(method, params, session_id)
        if method == "Page.captureScreenshot":
            self.taking.set()
            await self.taken.wait()
        return answer


async def aimed(chrome: SlowPictures) -> PageLens:
    lens = PageLens(
        FakeBrowser(),
        chrome,
        on_frame=lambda _jpeg, _page: None,
        on_opened=lambda _tab, _opener: None,
        on_closed=lambda _tab, _opener: None,
    )
    lens.pages["tab-1"] = None
    await lens.aim(HELD)
    chrome.calls.clear()
    return lens


@pytest.mark.anyio
async def test_a_press_waits_for_the_picture_being_taken() -> None:
    chrome = SlowPictures()
    lens = await aimed(chrome)
    async with asyncio.timeout(5), asyncio.TaskGroup() as at_once:
        at_once.create_task(lens.capture_crisp())
        await chrome.taking.wait()
        at_once.create_task(lens.point(Pointer(1, 0.5, 0.5, "down", "left", 1, 0, 0, 0), 450, 300))
        await asyncio.sleep(0.05)
        sent_early = "Input.dispatchMouseEvent" in chrome.methods
        chrome.taken.set()

    assert not sent_early
    assert chrome.methods[-1] == "Input.dispatchMouseEvent"


@pytest.mark.anyio
async def test_a_new_layout_waits_for_the_picture_being_taken() -> None:
    chrome = SlowPictures()
    lens = await aimed(chrome)
    async with asyncio.timeout(5), asyncio.TaskGroup() as at_once:
        at_once.create_task(lens.capture_crisp())
        await chrome.taking.wait()
        at_once.create_task(lens.aim(HANDED_BACK))
        await asyncio.sleep(0.05)
        sent_early = "Emulation.setDeviceMetricsOverride" in chrome.methods
        chrome.taken.set()

    assert not sent_early
    assert ("Emulation.setDeviceMetricsOverride", 1.0) in [
        (method, params.get("deviceScaleFactor")) for method, params in chrome.calls
    ]


def test_a_press_lands_where_the_user_pressed_as_a_picture_is_taken(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    taking = threading.Event()
    take = PageLens.capture_crisp

    async def announced(lens: PageLens) -> bytes | None:
        taking.set()
        return await take(lens)

    monkeypatch.setattr(PageLens, "capture_crisp", announced)
    with on_this_computer(data_dir, proxy=local_proxy()) as service:
        assert navigate(service, f"{pages}/painted.html").status_code == 200
        with watching(service) as viewer:
            take_over(service)
            layout_becomes(data_dir, "here", "900x600@1.5")
            in_the_page(
                data_dir,
                "here",
                "window.pressed = [];"
                "addEventListener('mousedown', (at) => pressed.push([at.clientX, at.clientY]))",
                visible=True,
            )
            for each in range(10):
                taking.clear()
                in_the_page(data_dir, "here", f"words.textContent = 'Copy {each}'", visible=True)
                assert taking.wait(10)
                for _ in range(4):
                    frame = pictured_at(viewer, PANE.width / PANE.height)
                    for action in ("down", "up"):
                        viewer.send(Pointer(frame.seq, 0.5, 0.75, action, "left", 1, 0, 0, 0))
                    time.sleep(0.02)

            deadline = time.monotonic() + 10
            pressed: list[list[int]] = []
            while len(pressed) < 40 and time.monotonic() < deadline:
                pressed = json.loads(
                    str(in_the_page(data_dir, "here", "JSON.stringify(pressed)", visible=True))
                )

    assert pressed == [[450, 450]] * 40
