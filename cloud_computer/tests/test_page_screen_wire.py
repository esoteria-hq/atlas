"""Wire-byte optimizations for PageScreen, PageLens, native screenshots, and teaching video."""

import asyncio
import io
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image, ImageDraw

from cloud_computer.browsers import Browsers
from cloud_computer.capture_video import screen_recording_arguments
from cloud_computer.page_screen import (
    SHARPEST,
    _PageScreen,  # pyright: ignore[reportPrivateUsage] - test verifies frame dedup and join directly
    _Viewer,  # pyright: ignore[reportPrivateUsage] - test inspects queued viewer frames directly
    picture_box,
)
from cloud_computer.page_screen_frames import CrispFrame, PageFrame, View, decode_to_viewer, encode
from cloud_computer.page_screen_lens import (
    JPEG_QUALITY,
    Fit,
    PageLens,
    Sight,
    _optimize_crisp_png,  # pyright: ignore[reportPrivateUsage] - test verifies PNG optimization directly
)


class _RecordingCDP:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def send_raw(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        del session_id
        self.calls.append((method, dict(params or {})))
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


def _blank_screen(viewer: _Viewer) -> _PageScreen:
    from collections import OrderedDict

    screen = _PageScreen.__new__(_PageScreen)
    screen._seq = 0  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._view = View(width=900, height=600, scale=2.0, keys="mac")  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._viewers = {viewer}  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._shapes = OrderedDict()  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._capturing_crisp = True  # pyright: ignore[reportPrivateUsage] - avoids scheduling settle task in sync unit test
    screen._settle_task = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._lens = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._nudged = asyncio.Event()  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._browsers = cast(Browsers, object())  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._status = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._page = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._tabs = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._dialog = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._file_chooser = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._downloads = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    screen._media = None  # pyright: ignore[reportPrivateUsage] - unit test seeds screen state
    return screen


@pytest.mark.anyio
async def test_screencast_uses_tuned_jpeg_quality_and_capped_dpr() -> None:
    cdp = _RecordingCDP()
    lens = PageLens(
        cast(Any, _FakeChrome()),
        cast(Any, cdp),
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


def test_framed_skips_identical_jpeg_and_sends_when_content_or_page_changes() -> None:
    viewer = _Viewer(cast(Any, _FakeSocket()))
    screen = _blank_screen(viewer)

    screen._framed(b"\xff\xd8\xffframe-a", (900.0, 600.0))  # pyright: ignore[reportPrivateUsage] - direct frame delivery test
    first = viewer.frame
    assert first is not None
    assert isinstance(decode_to_viewer(first), PageFrame)
    assert screen._seq == 1  # pyright: ignore[reportPrivateUsage] - inspects sequence after first frame

    viewer.frame = None
    screen._framed(b"\xff\xd8\xffframe-a", (900.0, 600.0))  # pyright: ignore[reportPrivateUsage] - duplicate frame should be skipped
    assert viewer.frame is None
    assert screen._seq == 1  # pyright: ignore[reportPrivateUsage] - duplicate frame must not advance sequence

    screen._framed(b"\xff\xd8\xffframe-a", (800.0, 600.0))  # pyright: ignore[reportPrivateUsage] - page dimension change must send
    assert viewer.frame is not None
    assert screen._seq == 2  # pyright: ignore[reportPrivateUsage] - dimension change advances sequence

    viewer.frame = None
    screen._framed(b"\xff\xd8\xffframe-b", (800.0, 600.0))  # pyright: ignore[reportPrivateUsage] - new image bytes must send
    assert viewer.frame is not None
    assert screen._seq == 3  # pyright: ignore[reportPrivateUsage] - new frame advances sequence

    class _GenLens:
        stream_gen = 2

    screen._lens = cast(Any, _GenLens())  # pyright: ignore[reportPrivateUsage] - simulates screencast restart
    viewer.frame = None
    screen._framed(b"\xff\xd8\xffframe-b", (800.0, 600.0))  # pyright: ignore[reportPrivateUsage] - restarted screencast must send even identical bytes
    assert viewer.frame is not None
    assert screen._seq == 4  # pyright: ignore[reportPrivateUsage] - restarted screencast advances sequence


def test_join_sends_only_crisp_when_up_to_date_and_only_jpeg_otherwise() -> None:
    existing = _Viewer(cast(Any, _FakeSocket()))
    screen = _blank_screen(existing)
    screen._last = encode(PageFrame(1, b"\xff\xd8\xffjpeg"))  # pyright: ignore[reportPrivateUsage] - seeds cached JPEG
    screen._last_crisp = encode(CrispFrame(1, b"\x89PNG\r\n\x1a\ncrisp"))  # pyright: ignore[reportPrivateUsage] - seeds cached crisp PNG

    joining_settled = _Viewer(cast(Any, _FakeSocket()))
    screen.join(joining_settled)
    assert list(joining_settled._said) == []  # pyright: ignore[reportPrivateUsage] - must not send JPEG alongside crisp PNG
    assert joining_settled.frame == screen._last_crisp  # pyright: ignore[reportPrivateUsage] - must send crisp PNG

    screen._last_crisp = None  # pyright: ignore[reportPrivateUsage] - clears crisp cache to test unsettled join
    joining_unsettled = _Viewer(cast(Any, _FakeSocket()))
    screen.join(joining_unsettled)
    assert list(joining_unsettled._said) == []  # pyright: ignore[reportPrivateUsage] - must not duplicate frame in queue
    assert joining_unsettled.frame == screen._last  # pyright: ignore[reportPrivateUsage] - must send cached JPEG when unsettled


@pytest.mark.anyio
async def test_capture_settled_skips_identical_crisp_png() -> None:
    class _ConstantCrispLens:
        dialog_open = False

        async def capture_crisp(self) -> bytes:
            return b"\x89PNG\r\n\x1a\nsame-png"

    viewer = _Viewer(cast(Any, _FakeSocket()))
    screen = _blank_screen(viewer)
    screen._seq = 1  # pyright: ignore[reportPrivateUsage] - seeds current sequence
    screen._capturing_crisp = False  # pyright: ignore[reportPrivateUsage] - enables crisp capture
    screen._lens = cast(Any, _ConstantCrispLens())  # pyright: ignore[reportPrivateUsage] - injects constant PNG lens

    await screen._capture_settled(1)  # pyright: ignore[reportPrivateUsage] - first capture sends crisp frame
    assert viewer.frame is not None
    assert isinstance(decode_to_viewer(viewer.frame), CrispFrame)

    viewer.frame = None
    await screen._capture_settled(1)  # pyright: ignore[reportPrivateUsage] - identical PNG is deduplicated
    assert viewer.frame is None


def test_optimize_crisp_png_shrinks_rgba_chrome_screenshots_losslessly() -> None:
    img = Image.new("RGBA", (600, 400), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    for y in range(20, 380, 30):
        draw.rectangle([20, y, 580, y + 20], fill=(240, 244, 248, 255))
        draw.text((30, y + 4), f"Row {y}: crisp UI text", fill=(15, 23, 42, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    chrome_png = buf.getvalue()

    optimized = _optimize_crisp_png(chrome_png)
    assert optimized.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(optimized) < len(chrome_png)
    assert Image.open(io.BytesIO(optimized)).tobytes() == img.convert("RGB").tobytes()
    # Non-PNG input falls back untouched.
    assert _optimize_crisp_png(b"not-a-png") == b"not-a-png"


def test_screen_recording_arguments_bound_resolution_and_crf() -> None:
    args = screen_recording_arguments(":99", 60, Path("/tmp/demo.mp4"))
    assert "-vf" in args
    assert "scale='min(1280,iw)':-2" in args
    assert "-preset" in args and args[args.index("-preset") + 1] == "veryfast"
    assert "-crf" in args and args[args.index("-crf") + 1] == "28"
