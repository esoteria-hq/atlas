"""Wire-byte optimizations for PageScreen, PageLens, native screenshots, and teaching video."""

import asyncio
import contextlib
import io
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from cloud_computer import page_screen
from cloud_computer.capture_video import screen_recording_arguments
from cloud_computer.page_screen import SHARPEST, PageScreens, picture_box
from cloud_computer.page_screen_frames import CrispFrame, PageFrame, View
from cloud_computer.page_screen_lens import JPEG_QUALITY, Fit, PageLens, Sight
from tests.fake_lens import (
    CrispControl,
    FakeBrowser,
    FakeBrowsers,
    FakeLens,
    FakeWebSocket,
    RecordingCDPClient,
)


@asynccontextmanager
async def _serving(
    monkeypatch: pytest.MonkeyPatch,
    *,
    crisp: CrispControl | None = None,
    settle_delay: float = 0.01,
) -> AsyncGenerator[tuple[PageScreens, FakeLens, FakeWebSocket]]:
    created: list[FakeLens] = []
    opened = asyncio.Event()
    monkeypatch.setattr(page_screen, "_SETTLE_DELAY", settle_delay)
    monkeypatch.setattr(
        PageLens,
        "open",
        FakeLens.open_factory(crisp=crisp, created=created, opened=opened),
    )
    browser = FakeBrowser(front_tab="tab-1")
    browsers = FakeBrowsers(browser=browser, task_id="task-1")
    screens = PageScreens(browsers, hidden=lambda text: text, tick=0.01)
    viewer = FakeWebSocket()
    viewer.push_view(View(width=900, height=600, scale=2.0, keys="mac"))
    serving = asyncio.create_task(screens.serve("task-1", viewer, on_input=lambda: None))
    try:
        async with asyncio.timeout(2.0):
            await opened.wait()
        await created[0].wait_fit()
        yield screens, created[0], viewer
    finally:
        viewer.disconnect()
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(serving, timeout=2.0)


@pytest.mark.anyio
async def test_screencast_uses_tuned_jpeg_quality_and_capped_dpr() -> None:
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
        Sight(tab="tab-1", fit=Fit(900, 600, 1.5), focused=True, picture=(1350, 900)),
        layout=(1280, 800, 1.0),
    )

    started = [params for method, params in cdp.calls if method == "Page.startScreencast"]
    assert len(started) == 1
    assert JPEG_QUALITY == 72
    assert started[0]["quality"] == 72
    assert started[0]["everyNthFrame"] == 1
    assert SHARPEST == 1.5
    assert picture_box(View(900, 600, 2.0, "mac")) == (1350, 900)


@pytest.mark.anyio
async def test_framed_skips_identical_jpeg_and_sends_when_content_or_page_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crisp = CrispControl(png=None)
    async with _serving(monkeypatch, crisp=crisp, settle_delay=60.0) as (_, lens, viewer):
        lens.emit_frame(b"\xff\xd8\xffframe-a", (900.0, 600.0))
        frames = await viewer.wait_frames(1)
        assert isinstance(frames[0], PageFrame)
        assert frames[0].seq == 1

        lens.emit_frame(b"\xff\xd8\xffframe-a", (900.0, 600.0))
        await asyncio.sleep(0.02)
        assert len(viewer.frames()) == 1

        lens.emit_frame(b"\xff\xd8\xffframe-a", (800.0, 600.0))
        frames = await viewer.wait_frames(2)
        assert isinstance(frames[1], PageFrame)
        assert frames[1].seq == 2

        lens.emit_frame(b"\xff\xd8\xffframe-b", (800.0, 600.0))
        frames = await viewer.wait_frames(3)
        assert isinstance(frames[2], PageFrame)
        assert frames[2].seq == 3

        lens.stream_gen += 1
        lens.emit_frame(b"\xff\xd8\xffframe-b", (800.0, 600.0))
        frames = await viewer.wait_frames(4)
        assert isinstance(frames[3], PageFrame)
        assert frames[3].seq == 4


@pytest.mark.anyio
async def test_join_sends_only_crisp_when_up_to_date_and_only_jpeg_otherwise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    release.set()
    crisp = CrispControl(
        png=b"\x89PNG\r\n\x1a\ncrisp",
        started=started,
        release=release,
    )
    async with _serving(monkeypatch, crisp=crisp, settle_delay=0.01) as (screens, lens, viewer):
        lens.emit_frame(b"\xff\xd8\xffjpeg-1", (900.0, 600.0))
        frames = await viewer.wait_frames(2)
        assert isinstance(frames[0], PageFrame)
        assert isinstance(frames[1], CrispFrame)

        joining_settled = FakeWebSocket()
        settled_task = asyncio.create_task(
            screens.serve("task-1", joining_settled, on_input=lambda: None)
        )
        try:
            settled_frames = await joining_settled.wait_frames(1)
            await asyncio.sleep(0.02)
            assert len(settled_frames) == 1
            assert isinstance(settled_frames[0], CrispFrame)
            assert settled_frames[0].png == b"\x89PNG\r\n\x1a\ncrisp"
        finally:
            joining_settled.disconnect()
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(settled_task, timeout=2.0)

        release.clear()
        lens.emit_frame(b"\xff\xd8\xffjpeg-2", (900.0, 600.0))
        await viewer.wait_frames(3)

        joining_unsettled = FakeWebSocket()
        unsettled_task = asyncio.create_task(
            screens.serve("task-1", joining_unsettled, on_input=lambda: None)
        )
        try:
            unsettled_frames = await joining_unsettled.wait_frames(1)
            await asyncio.sleep(0.02)
            assert len(unsettled_frames) == 1
            assert isinstance(unsettled_frames[0], PageFrame)
            assert unsettled_frames[0].jpeg == b"\xff\xd8\xffjpeg-2"
        finally:
            release.set()
            joining_unsettled.disconnect()
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(unsettled_task, timeout=2.0)


@pytest.mark.anyio
async def test_capture_settled_skips_identical_crisp_png(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    crisp = CrispControl(png=b"\x89PNG\r\n\x1a\nsame-png", started=started, release=release)
    async with _serving(monkeypatch, crisp=crisp, settle_delay=0.01) as (_, lens, viewer):
        lens.emit_frame(b"\xff\xd8\xffframe-1", (900.0, 600.0))
        await asyncio.wait_for(started.wait(), timeout=2.0)

        # An in-flight JPEG during capture 1 reschedules capture 2 with _last_crisp populated.
        lens.emit_frame(b"\xff\xd8\xffframe-2", (900.0, 600.0))
        await viewer.wait_frames(2)
        release.set()

        await viewer.wait_frames(3)
        await crisp.wait_calls(2)
        await asyncio.sleep(0.02)

        crisp_frames = [f for f in viewer.frames() if isinstance(f, CrispFrame)]
        assert len(crisp_frames) == 1


@pytest.mark.anyio
async def test_optimize_crisp_png_shrinks_rgba_chrome_screenshots_losslessly() -> None:
    img = Image.new("RGBA", (600, 400), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    for y in range(20, 380, 30):
        draw.rectangle([20, y, 580, y + 20], fill=(240, 244, 248, 255))
        draw.text((30, y + 4), f"Row {y}: crisp UI text", fill=(15, 23, 42, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    chrome_png = buf.getvalue()

    cdp = RecordingCDPClient(screenshot_png=chrome_png)
    lens = PageLens(
        FakeBrowser(),
        cdp,
        on_frame=lambda _jpeg, _page: None,
        on_opened=lambda _tid, _opener: None,
        on_closed=lambda _tid, _opener: None,
    )
    lens.pages["tab-1"] = None
    await lens.aim(
        Sight(tab="tab-1", fit=Fit(600, 400, 1.0), focused=True, picture=(600, 400)),
        layout=(1280, 800, 1.0),
    )

    optimized = await lens.capture_crisp()
    assert optimized is not None
    assert optimized.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(optimized) < len(chrome_png)
    assert Image.open(io.BytesIO(optimized)).tobytes() == img.convert("RGB").tobytes()

    cdp.screenshot_png = b"not-a-png"
    assert await lens.capture_crisp() == b"not-a-png"


def test_screen_recording_arguments_bound_resolution_and_crf() -> None:
    args = screen_recording_arguments(":99", 60, Path("/tmp/demo.mp4"))
    assert "-vf" in args
    assert "scale='min(1280,iw)':-2" in args
    assert "-preset" in args and args[args.index("-preset") + 1] == "veryfast"
    assert "-crf" in args and args[args.index("-crf") + 1] == "28"
