"""Unit tests for glitch-free PageScreen / PageLens resizing when expanding Atlas's browser."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest

from cloud_computer import page_screen
from cloud_computer.page_screen import PageScreens, pane_fit, picture_box
from cloud_computer.page_screen_frames import CrispFrame, PageFrame, PageShown, View
from cloud_computer.page_screen_lens import Fit, PageLens, Sight
from tests.fake_lens import (
    CrispControl,
    FakeBrowser,
    FakeBrowsers,
    FakeLens,
    FakeWebSocket,
    RecordingCDPClient,
)


@asynccontextmanager
async def _serving_slow_crisp(
    monkeypatch: pytest.MonkeyPatch,
    *,
    started: asyncio.Event,
    release: asyncio.Event,
    png: bytes = b"\x89PNG\r\n\x1a\nstale",
) -> AsyncGenerator[tuple[FakeBrowser, FakeLens, FakeWebSocket]]:
    created: list[FakeLens] = []
    opened = asyncio.Event()
    crisp = CrispControl(png=png, started=started, release=release)
    tabs = {
        "tab-1": PageShown("https://one.test", "One"),
        "tab-2": PageShown("https://two.test", "Two"),
    }
    monkeypatch.setattr(page_screen, "_SETTLE_DELAY", 0.01)
    monkeypatch.setattr(
        PageLens,
        "open",
        FakeLens.open_factory(initial_tabs=tabs, crisp=crisp, created=created, opened=opened),
    )
    browser = FakeBrowser(front_tab="tab-1")
    browsers = FakeBrowsers(browser=browser, task_id="task-1")
    screens = PageScreens(browsers, hidden=lambda text: text, tick=0.01)
    viewer = FakeWebSocket()
    viewer.push_view(View(width=500, height=700, scale=2.0, keys="mac"))
    serving = asyncio.create_task(screens.serve("task-1", viewer, on_input=lambda: None))
    try:
        async with asyncio.timeout(2.0):
            await opened.wait()
        await created[0].wait_fit()
        yield browser, created[0], viewer
    finally:
        release.set()
        viewer.disconnect()
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(serving, timeout=2.0)


@pytest.mark.anyio
async def test_aim_stops_screencast_before_clearing_device_metrics_on_resize() -> None:
    cdp = RecordingCDPClient()
    lens = PageLens(
        FakeBrowser(),
        cdp,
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

    methods = cdp.methods
    stop_at = methods.index("Page.stopScreencast")
    clear_at = methods.index("Emulation.clearDeviceMetricsOverride")
    set_at = methods.index("Emulation.setDeviceMetricsOverride")
    start_at = methods.index("Page.startScreencast")
    assert stop_at < clear_at < set_at < start_at, methods


@pytest.mark.anyio
async def test_capture_settled_drops_stale_png_when_view_changes_during_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    async with _serving_slow_crisp(monkeypatch, started=started, release=release) as (
        _,
        lens,
        viewer,
    ):
        lens.emit_frame(b"\xff\xd8\xffinitial", (500.0, 700.0))
        await asyncio.wait_for(started.wait(), timeout=2.0)

        aims_before = len(lens.aims)
        viewer.push_view(View(width=1180, height=620, scale=2.0, keys="mac"))
        await lens.wait_aims(aims_before + 1)
        release.set()
        await asyncio.sleep(0.03)

        assert not [f for f in viewer.frames() if isinstance(f, CrispFrame)]


@pytest.mark.anyio
async def test_capture_settled_keeps_crisp_png_when_screenshot_bumps_seq_without_resize(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    async with _serving_slow_crisp(
        monkeypatch, started=started, release=release, png=b"\x89PNG\r\n\x1a\ncurrent"
    ) as (_, lens, viewer):
        lens.emit_frame(b"\xff\xd8\xffframe-1", (500.0, 700.0))
        await asyncio.wait_for(started.wait(), timeout=2.0)

        # Page.captureScreenshot itself emits a screencast frame that bumps seq without switching.
        lens.emit_frame(b"\xff\xd8\xffframe-2", (500.0, 700.0))
        await viewer.wait_frames(2)
        release.set()

        frames = await viewer.wait_frames(3)
        assert isinstance(frames[0], PageFrame)
        assert isinstance(frames[1], PageFrame)
        assert isinstance(frames[2], CrispFrame)
        assert frames[2].png == b"\x89PNG\r\n\x1a\ncurrent"


@pytest.mark.anyio
async def test_capture_settled_drops_stale_png_when_tab_switches_during_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    async with _serving_slow_crisp(
        monkeypatch, started=started, release=release, png=b"\x89PNG\r\n\x1a\ntab-1-stale"
    ) as (browser, lens, viewer):
        lens.emit_frame(b"\xff\xd8\xfftab-1", (500.0, 700.0))
        await asyncio.wait_for(started.wait(), timeout=2.0)

        browser.screen.front_tab = "tab-2"
        await lens.wait_tab("tab-2")
        lens.crisp.png = b"\x89PNG\r\n\x1a\ntab-2-fresh"
        release.set()
        await asyncio.sleep(0.03)

        crisp_frames = [f for f in viewer.frames() if isinstance(f, CrispFrame)]
        assert all(frame.png != b"\x89PNG\r\n\x1a\ntab-1-stale" for frame in crisp_frames)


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
