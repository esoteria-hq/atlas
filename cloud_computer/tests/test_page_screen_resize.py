"""Unit tests for glitch-free PageScreen / PageLens resizing when expanding Atlas's browser."""

import asyncio
from typing import Any, cast

import pytest

from cloud_computer.browsers import Browsers
from cloud_computer.page_screen import (
    _PageScreen,  # pyright: ignore[reportPrivateUsage] - test exercises _PageScreen directly
    _Viewer,  # pyright: ignore[reportPrivateUsage] - test inspects viewer frame queue directly
    pane_fit,
    picture_box,
)
from cloud_computer.page_screen_frames import View
from cloud_computer.page_screen_lens import Fit, PageLens, Sight


class _FakeCDP:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def send_raw(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        del params, session_id
        self.calls.append(method)
        if method == "Target.attachToTarget":
            return {"sessionId": "sess-1"}
        return {}


class _FakeTransfers:
    async def reassert(self) -> None:
        return None


class _FakeChrome:
    transfers = _FakeTransfers()


class _FakeSocket:
    async def send_bytes(self, data: bytes) -> None:
        del data


class _SlowCrispLens:
    dialog_open = False

    def __init__(self, started: asyncio.Event, release: asyncio.Event) -> None:
        self._started = started
        self._release = release

    async def capture_crisp(self) -> bytes:
        self._started.set()
        await self._release.wait()
        return b"\x89PNG\r\n\x1a\nstale"


@pytest.mark.anyio
async def test_aim_stops_screencast_before_clearing_device_metrics_on_resize() -> None:
    cdp = _FakeCDP()
    lens = PageLens(
        cast(Any, _FakeChrome()),
        cast(Any, cdp),
        on_frame=lambda _jpeg, _page: None,
        on_opened=lambda _tid, _opener: None,
        on_closed=lambda _tid, _opener: None,
    )
    lens.pages["tab-1"] = None

    await lens.aim(
        Sight(tab="tab-1", fit=Fit(768, 900, 1.0), focused=False, picture=(768, 900)),
        layout=(1280, 800, 1.0),
    )
    cdp.calls.clear()

    await lens.aim(
        Sight(tab="tab-1", fit=Fit(1180, 620, 2.0), focused=True, picture=(2360, 1240)),
        layout=(1280, 800, 1.0),
    )

    stop_at = cdp.calls.index("Page.stopScreencast")
    clear_at = cdp.calls.index("Emulation.clearDeviceMetricsOverride")
    set_at = cdp.calls.index("Emulation.setDeviceMetricsOverride")
    start_at = cdp.calls.index("Page.startScreencast")
    assert stop_at < clear_at < set_at < start_at, cdp.calls


@pytest.mark.anyio
async def test_capture_settled_drops_stale_png_when_view_changes_during_capture() -> None:
    screen = _PageScreen.__new__(_PageScreen)
    screen._seq = 1  # pyright: ignore[reportPrivateUsage] - seeds initial frame sequence
    screen._view = View(width=500, height=700, scale=2.0, keys="mac")  # pyright: ignore[reportPrivateUsage] - seeds initial viewport
    viewer = _Viewer(cast(Any, _FakeSocket()))
    screen._viewers = {viewer}  # pyright: ignore[reportPrivateUsage] - attaches fake viewer
    started, release = asyncio.Event(), asyncio.Event()
    screen._lens = cast(Any, _SlowCrispLens(started, release))  # pyright: ignore[reportPrivateUsage] - injects slow crisp capture
    screen._capturing_crisp = False  # pyright: ignore[reportPrivateUsage] - seeds capture flag
    screen._last_crisp = None  # pyright: ignore[reportPrivateUsage] - seeds cached crisp frame
    screen._settle_task = None  # pyright: ignore[reportPrivateUsage] - seeds settle task slot
    screen._nudged = asyncio.Event()  # pyright: ignore[reportPrivateUsage] - seeds follow nudge event
    screen._browsers = cast(Browsers, object())  # pyright: ignore[reportPrivateUsage] - satisfies attribute access

    capture = asyncio.create_task(screen._capture_settled(1))  # pyright: ignore[reportPrivateUsage] - triggers settled capture directly
    await asyncio.wait_for(started.wait(), timeout=2.0)

    screen.viewed(View(width=1180, height=620, scale=2.0, keys="mac"))
    release.set()
    await capture

    assert viewer.frame is None
    assert screen._last_crisp is None  # pyright: ignore[reportPrivateUsage] - asserts stale crisp frame was dropped


@pytest.mark.anyio
async def test_capture_settled_keeps_crisp_png_when_screenshot_bumps_seq_without_resize() -> None:
    screen = _PageScreen.__new__(_PageScreen)
    screen._seq = 1  # pyright: ignore[reportPrivateUsage] - seeds initial frame sequence
    screen._view = View(width=500, height=700, scale=2.0, keys="mac")  # pyright: ignore[reportPrivateUsage] - seeds initial viewport
    viewer = _Viewer(cast(Any, _FakeSocket()))
    screen._viewers = {viewer}  # pyright: ignore[reportPrivateUsage] - attaches fake viewer
    started, release = asyncio.Event(), asyncio.Event()
    screen._lens = cast(Any, _SlowCrispLens(started, release))  # pyright: ignore[reportPrivateUsage] - injects slow crisp capture
    screen._capturing_crisp = False  # pyright: ignore[reportPrivateUsage] - seeds capture flag
    screen._last_crisp = None  # pyright: ignore[reportPrivateUsage] - seeds cached crisp frame
    screen._settle_task = None  # pyright: ignore[reportPrivateUsage] - seeds settle task slot
    screen._nudged = asyncio.Event()  # pyright: ignore[reportPrivateUsage] - seeds follow nudge event
    screen._browsers = cast(Browsers, object())  # pyright: ignore[reportPrivateUsage] - satisfies attribute access

    capture = asyncio.create_task(screen._capture_settled(1))  # pyright: ignore[reportPrivateUsage] - triggers settled capture directly
    await asyncio.wait_for(started.wait(), timeout=2.0)

    # Page.captureScreenshot itself triggers an in-flight screencast frame that bumps _seq.
    screen._seq = 2  # pyright: ignore[reportPrivateUsage] - simulates screencast frame emitted by captureScreenshot
    release.set()
    await capture

    assert viewer.frame is not None
    assert screen._last_crisp == viewer.frame  # pyright: ignore[reportPrivateUsage] - asserts crisp frame delivered for current seq


def test_pane_fit_caps_portrait_height_on_narrow_tall_pane_and_keeps_landscape() -> None:
    assert pane_fit(View(width=500, height=400, scale=2.0, keys="pc"), 2.0) == Fit(768, 614, 2.0)
    tall = pane_fit(View(width=400, height=720, scale=2.0, keys="mac"), 2.0)
    assert tall.width == 768
    assert tall.height <= 900
    assert tall.scale == 2.0


def test_picture_box_never_downscales_below_rendered_fit_dimensions() -> None:
    narrow = View(width=460, height=640, scale=1.0, keys="pc")
    fit = pane_fit(narrow, 1.0)
    pic_w, pic_h = picture_box(narrow, fit)
    assert pic_w >= fit.width
    assert pic_h >= fit.height
