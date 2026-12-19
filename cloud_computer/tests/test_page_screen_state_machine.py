"""Seeded stateful property test fuzzing PageScreens / Control with FakeLens across interleaved
tab switches, popups, stream_gen bumps, in-flight capture_crisp settlements, Take over / Hand back,
viewer resizes, and viewer input."""

from __future__ import annotations

import asyncio
import contextlib
import random
from typing import Any

import pytest

from cloud_computer import page_screen as page_screen_mod
from cloud_computer.page_screen import PageScreens
from cloud_computer.page_screen_frames import (
    Key,
    Keys,
    PageFrame,
    PageShown,
    Pointer,
    TabAction,
    View,
    encode,
)
from cloud_computer.page_screen_lens import PageLens
from cloud_computer.screen import Control
from tests.fake_lens import CrispControl, FakeBrowser, FakeBrowsers, FakeLens, FakeWebSocket

_TABS = ("tab-1", "tab-2", "tab-3")
_POPUPS = ("popup-1", "popup-2")
_CLOSABLE = ("popup-1", "popup-2", "tab-2", "tab-3")
_VIEWS: tuple[tuple[int, int, float, Keys], ...] = (
    (500, 700, 2.0, "mac"),
    (900, 600, 2.0, "mac"),
    (1180, 620, 1.5, "pc"),
)


def _identity(text: str) -> str:
    return text


def _tag_png(capture_id: int) -> bytes:
    return f"\x89PNG\r\n\x1a\ncap-{capture_id}".encode("latin1")


def _parse_png_id(png: bytes) -> int | None:
    marker = b"cap-"
    idx = png.find(marker)
    if idx < 0:
        return None
    try:
        return int(png[idx + len(marker) :].decode("ascii"))
    except ValueError:
        return None


class _PageScreenHarness:
    """Drives one real PageScreens + Control session against FakeLens for a seeded trace."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self._task_id = "task-sm"
        self._browser = FakeBrowser(front_tab="tab-1")
        self._browsers = FakeBrowsers(browser=self._browser, task_id=self._task_id)
        self._control: Control = self._browsers.control(self._task_id)
        self._crisp_started = asyncio.Event()
        self._crisp_release = asyncio.Event()
        self._crisp_release.set()
        self._opened = asyncio.Event()
        self._created_lenses: list[FakeLens] = []
        self._crisp = CrispControl(
            png=_tag_png(0),
            started=self._crisp_started,
            release=self._crisp_release,
        )
        initial_tabs = {tid: PageShown(f"https://{tid}.test", tid) for tid in _TABS}
        monkeypatch.setattr(page_screen_mod, "_SETTLE_DELAY", 0.001)
        monkeypatch.setattr(
            PageLens,
            "open",
            FakeLens.open_factory(
                initial_tabs=initial_tabs,
                crisp=self._crisp,
                created=self._created_lenses,
                opened=self._opened,
            ),
        )
        self._screens = PageScreens(self._browsers, hidden=_identity, tick=0.005)
        self._viewer = FakeWebSocket()
        self._serving_task: asyncio.Task[None] | None = None
        self._lens: FakeLens | None = None
        self._automation_task: asyncio.Task[None] | None = None
        self._automation_release: asyncio.Event | None = None
        self._take_over_task: asyncio.Task[None] | None = None
        self._current_view = _VIEWS[0]
        self._frame_counter = 0
        self._capture_counter = 0
        self._last_delivered_seq = 0
        self._last_stream_gen = 0
        self._seen_frame_count = 0
        self._forbidden_crisp_ids: set[int] = set()
        self._input_violations: list[str] = []
        self._stale_crisp_violations: list[str] = []

    async def start(self) -> None:
        w, h, scale, keys = _VIEWS[0]
        self._viewer.push_view(View(width=w, height=h, scale=scale, keys=keys))
        self._serving_task = asyncio.create_task(
            self._screens.serve(self._task_id, self._viewer, on_input=lambda: None)
        )
        async with asyncio.timeout(5.0):
            await self._opened.wait()
        lens = self._created_lenses[-1]
        await lens.wait_fit()
        self._lens = lens
        self._last_stream_gen = lens.stream_gen
        self._install_assertions(lens)

    def _install_assertions(self, lens: FakeLens) -> None:
        orig_point = lens.point
        orig_press = lens.press
        orig_new_tab = lens.new_tab
        orig_capture_crisp = lens.capture_crisp

        async def _checked_point(*args: Any, **kwargs: Any) -> Any:
            if not self._control.may_input:
                self._input_violations.append("point delivered while control.may_input was False")
            return await orig_point(*args, **kwargs)

        async def _checked_press(*args: Any, **kwargs: Any) -> Any:
            if not self._control.may_input:
                self._input_violations.append("press delivered while control.may_input was False")
            return await orig_press(*args, **kwargs)

        async def _checked_new_tab(*args: Any, **kwargs: Any) -> Any:
            if not self._control.may_input:
                self._input_violations.append("new_tab delivered while control.may_input was False")
            return await orig_new_tab(*args, **kwargs)

        async def _tracked_capture_crisp() -> bytes | None:
            self._capture_counter += 1
            capture_id = self._capture_counter
            started_state = (lens.tab, lens.stream_gen, self._current_view)
            self._crisp.png = _tag_png(capture_id)
            png = await orig_capture_crisp()
            finished_state = (lens.tab, lens.stream_gen, self._current_view)
            if png is not None and started_state != finished_state:
                self._forbidden_crisp_ids.add(capture_id)
            return png

        self._monkeypatch.setattr(lens, "point", _checked_point)
        self._monkeypatch.setattr(lens, "press", _checked_press)
        self._monkeypatch.setattr(lens, "new_tab", _checked_new_tab)
        self._monkeypatch.setattr(lens, "capture_crisp", _tracked_capture_crisp)

    def _lens_now(self) -> FakeLens:
        assert self._lens is not None
        return self._lens

    async def _step_automation_and_tabs(self, action: str, rng: random.Random) -> bool:
        lens = self._lens_now()
        if action == "atlas_starts_automation":
            if self._automation_task is None and self._control.holder == "atlas":
                entered, release = asyncio.Event(), asyncio.Event()
                self._automation_release = release

                async def _hold() -> None:
                    async with self._control.automation():
                        entered.set()
                        await release.wait()

                self._automation_task = asyncio.create_task(_hold())
                await entered.wait()
            return True
        if action == "atlas_ends_automation":
            if self._automation_task is not None and self._automation_release is not None:
                self._automation_release.set()
                with contextlib.suppress(BaseException):
                    await asyncio.wait_for(self._automation_task, timeout=1.0)
                self._automation_task = None
                self._automation_release = None
                if self._take_over_task is not None:
                    with contextlib.suppress(BaseException):
                        await asyncio.wait_for(self._take_over_task, timeout=1.0)
                    self._take_over_task = None
                await asyncio.sleep(0.008)
            return True
        if action == "atlas_switches_tab":
            tab_id = rng.choice(_TABS)
            if tab_id in lens.pages:
                self._browser.screen.front_tab = tab_id
                await asyncio.sleep(0.008)
            return True
        if action == "open_popup_tab":
            tab_id = rng.choice(_POPUPS)
            lens.open_tab(tab_id, opener_id=lens.tab, url=f"https://{tab_id}.test", title=tab_id)
            await asyncio.sleep(0.008)
            return True
        if action == "close_tab":
            tab_id = rng.choice(_CLOSABLE)
            if tab_id in lens.pages and len(lens.pages) > 1:
                if self._browser.screen.front_tab == tab_id:
                    remaining = [t for t in lens.pages if t != tab_id]
                    self._browser.screen.front_tab = remaining[0]
                lens.remove_tab(tab_id)
                await asyncio.sleep(0.008)
            return True
        return False

    async def _step_control_and_viewer(self, action: str, rng: random.Random) -> bool:
        lens = self._lens_now()
        if action == "user_takes_over":
            if self._control.holder != "rep" and self._take_over_task is None:

                async def _handoff() -> None:
                    await self._control.take_over_safely()
                    await self._screens.taken_over(self._task_id)

                if self._automation_task is not None:
                    self._take_over_task = asyncio.create_task(_handoff())
                    await asyncio.sleep(0.004)
                else:
                    await _handoff()
                    await asyncio.sleep(0.008)
            return True
        if action == "user_hands_back":
            if self._control.holder == "rep" and self._automation_task is None:
                await self._screens.handed_back(self._task_id)
                await self._control.hand_back_safely()
                await asyncio.sleep(0.008)
            return True
        if action == "viewer_resizes":
            view_spec = rng.choice(_VIEWS)
            self._current_view = view_spec
            w, h, scale, keys = view_spec
            self._viewer.push_view(View(width=w, height=h, scale=scale, keys=keys))
            await asyncio.sleep(0.008)
            return True
        if action == "viewer_switches_tab":
            tab_id = rng.choice(_TABS)
            if tab_id in lens.pages:
                self._viewer.push_bytes(encode(TabAction("switch", tab_id)))
                await asyncio.sleep(0.008)
            return True
        if action == "viewer_sends_input":
            if rng.choice((True, False)):
                msg: Pointer | Key = Pointer(
                    seq=max(1, self._last_delivered_seq),
                    x=0.5,
                    y=0.5,
                    action="down",
                    button="left",
                    modifiers=0,
                    clicks=1,
                    dx=0.0,
                    dy=0.0,
                )
            else:
                msg = Key(
                    action="down",
                    key="a",
                    code="KeyA",
                    key_code=65,
                    modifiers=0,
                    repeat=False,
                    location=0,
                )
            self._viewer.push_bytes(encode(msg))
            await asyncio.sleep(0.008)
            return True
        return False

    async def step(self, rng: random.Random) -> None:
        action = rng.choice(
            (
                "atlas_starts_automation",
                "atlas_ends_automation",
                "atlas_switches_tab",
                "open_popup_tab",
                "close_tab",
                "user_takes_over",
                "user_hands_back",
                "viewer_resizes",
                "viewer_switches_tab",
                "viewer_sends_input",
                "emit_jpeg",
                "bump_stream_gen",
                "release_crisp",
            )
        )
        if await self._step_automation_and_tabs(action, rng):
            return
        if await self._step_control_and_viewer(action, rng):
            return
        lens = self._lens_now()
        if action == "emit_jpeg":
            self._frame_counter += 1
            jpeg = f"\xff\xd8\xffframe-{self._frame_counter}".encode("latin1")
            hold_crisp = rng.choice((True, False))
            if hold_crisp and self._crisp_release.is_set():
                self._crisp_started.clear()
                self._crisp_release.clear()
            lens.emit_frame(jpeg, (900.0, 600.0))
            if hold_crisp and not self._crisp_release.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._crisp_started.wait(), timeout=0.03)
            else:
                await asyncio.sleep(0.008)
        elif action == "bump_stream_gen":
            lens.stream_gen += 1
            await asyncio.sleep(0.002)
        elif action == "release_crisp":
            if not self._crisp_release.is_set():
                self._crisp_release.set()
                await asyncio.sleep(0.015)

    def assert_invariants(self) -> None:
        lens = self._lens_now()
        frames = self._viewer.frames()
        new_frames = frames[self._seen_frame_count :]
        self._seen_frame_count = len(frames)
        for frame in new_frames:
            if isinstance(frame, PageFrame):
                assert frame.seq > self._last_delivered_seq, (
                    f"PageFrame seq went backwards: {frame.seq} <= {self._last_delivered_seq}"
                )
                self._last_delivered_seq = frame.seq
            else:
                assert frame.seq >= self._last_delivered_seq, (
                    f"CrispFrame seq went backwards: {frame.seq} < {self._last_delivered_seq}"
                )
                self._last_delivered_seq = frame.seq
                cap_id = _parse_png_id(frame.png)
                if cap_id in self._forbidden_crisp_ids:
                    self._stale_crisp_violations.append(
                        f"delivered stale CrispFrame cap-{cap_id} after tab/gen/view switch"
                    )
        assert lens.stream_gen >= self._last_stream_gen, (
            f"stream_gen regressed: {lens.stream_gen} < {self._last_stream_gen}"
        )
        self._last_stream_gen = lens.stream_gen
        assert not self._stale_crisp_violations, "; ".join(self._stale_crisp_violations)
        assert not self._input_violations, "; ".join(self._input_violations)

    async def close(self) -> None:
        self._crisp_release.set()
        if self._automation_release is not None:
            self._automation_release.set()
        for task in (self._automation_task, self._take_over_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(BaseException):
                    await task
        self._viewer.disconnect()
        if self._serving_task is not None:
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(self._serving_task, timeout=1.0)
        await asyncio.sleep(0.01)


async def _run_seeded_trace(seed: int, steps: int, monkeypatch: pytest.MonkeyPatch) -> None:
    rng = random.Random(seed)
    harness = _PageScreenHarness(monkeypatch)
    await harness.start()
    try:
        harness.assert_invariants()
        for _ in range(steps):
            await harness.step(rng)
            harness.assert_invariants()
    finally:
        await harness.close()


def test_page_screen_state_machine_preserves_monotonicity_freshness_and_input_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _all_seeds() -> None:
        for seed in range(25):
            await _run_seeded_trace(seed, steps=25, monkeypatch=monkeypatch)

    asyncio.run(_all_seeds())
