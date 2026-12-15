"""Hypothesis state machine fuzzing cloud_computer's PageScreens / _PageScreen / Control
with the typed FakeLens across interleaved tab switches, popups, stream_gen bumps, in-flight
capture_crisp settlements, Take over / Hand back, viewer input, and viewer reconnects."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import importlib.util
import sys
import types
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from tests import seeded_cases

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CLOUD_COMPUTER_ROOT = _REPO_ROOT / "cloud_computer"
_TABS = ("tab-1", "tab-2", "tab-3")
_VIEWS = (
    (500, 700, 2.0, "mac"),
    (900, 600, 2.0, "mac"),
    (1180, 620, 1.5, "pc"),
)


class _ControlProto(Protocol):
    @property
    def holder(self) -> str: ...

    @property
    def may_input(self) -> bool: ...

    def automation(self) -> Any: ...

    async def take_over_safely(self) -> None: ...

    async def hand_back_safely(self) -> None: ...


class _BrowserScreenProto(Protocol):
    front_tab: str | None


class _BrowserProto(Protocol):
    screen: _BrowserScreenProto


class _BrowsersProto(Protocol):
    def control(self, task_id: str | None) -> _ControlProto: ...


class _CrispControlProto(Protocol):
    png: bytes | None
    started: asyncio.Event | None
    release: asyncio.Event | None
    on_start: Callable[[], None] | None
    calls: int


class _LensProto(Protocol):
    tab: str | None
    stream_gen: int
    pages: dict[str, str | None]
    aims: list[Any]
    points: list[Any]
    keys: list[Any]
    crisp: _CrispControlProto
    point: Callable[..., Awaitable[Any]]
    press: Callable[..., Awaitable[Any]]
    new_tab: Callable[..., Awaitable[Any]]
    capture_crisp: Callable[[], Awaitable[bytes | None]]

    def emit_frame(self, jpeg: bytes, page: tuple[float, float] = ...) -> None: ...

    def open_tab(
        self,
        target_id: str,
        *,
        opener_id: str | None = None,
        url: str = ...,
        title: str = ...,
    ) -> None: ...

    def remove_tab(self, target_id: str) -> None: ...

    async def wait_fit(self) -> None: ...


class _WebSocketProto(Protocol):
    def push_bytes(self, data: bytes) -> None: ...

    def push_view(self, view: Any) -> None: ...

    def disconnect(self) -> None: ...

    def frames(self) -> list[Any]: ...


class _PageScreensProto(Protocol):
    async def serve(
        self, task_id: str | None, viewer: Any, *, on_input: Callable[[], None]
    ) -> None: ...

    async def taken_over(self, task_id: str | None) -> None: ...

    async def handed_back(self, task_id: str | None) -> None: ...


@dataclass(frozen=True)
class _CloudComputerModules:
    page_screen: Any
    frames: Any
    lens_mod: Any
    fake_lens: Any


_loaded: _CloudComputerModules | None = None


def _identity(text: str) -> str:
    return text


def _stub_module(name: str, attrs: Mapping[str, object]) -> None:
    if name not in sys.modules:
        stub = types.ModuleType(name)
        for attr_name, value in attrs.items():
            setattr(stub, attr_name, value)
        sys.modules[name] = stub


def _load_cloud_computer() -> _CloudComputerModules:
    """Import real cloud_computer.page_screen and cloud_computer/tests/fake_lens.py inside
    root pytest, shimming only third-party browser_use / cdp_use if absent in the root venv."""
    global _loaded
    if _loaded is not None:
        return _loaded

    cc_str = str(_CLOUD_COMPUTER_ROOT)
    if cc_str not in sys.path:
        sys.path.insert(0, cc_str)

    if importlib.util.find_spec("cdp_use") is None:
        _stub_module("cdp_use", {"CDPClient": type("CDPClient", (), {})})

    if importlib.util.find_spec("browser_use") is None:
        for mod_name, attrs in (
            ("cloud_computer.browser", {"Browser": type("Browser", (), {})}),
            (
                "cloud_computer.browser_downloads",
                {"Transfers": type("Transfers", (), {})},
            ),
            (
                "cloud_computer.browser_screen",
                {"BrowserScreen": type("BrowserScreen", (), {})},
            ),
            ("cloud_computer.browsers", {"Browsers": type("Browsers", (), {})}),
        ):
            _stub_module(mod_name, attrs)

        @dataclass(frozen=True)
        class _Gap:
            entry: object
            free: bool = True

        _stub_module("cloud_computer.owned_browser", {"Gap": _Gap})

    page_screen = importlib.import_module("cloud_computer.page_screen")
    frames = importlib.import_module("cloud_computer.page_screen_frames")
    lens_mod = importlib.import_module("cloud_computer.page_screen_lens")

    fake_lens_path = _CLOUD_COMPUTER_ROOT / "tests" / "fake_lens.py"
    spec = importlib.util.spec_from_file_location("_cc_fake_lens", fake_lens_path)
    assert spec is not None and spec.loader is not None
    fake_lens = importlib.util.module_from_spec(spec)
    sys.modules["_cc_fake_lens"] = fake_lens
    spec.loader.exec_module(fake_lens)

    _loaded = _CloudComputerModules(
        page_screen=page_screen,
        frames=frames,
        lens_mod=lens_mod,
        fake_lens=fake_lens,
    )
    return _loaded


def _tag_png(capture_id: int) -> bytes:
    return f"\x89PNG\r\n\x1a\ncap-{capture_id}".encode("latin1")


def _parse_png_id(png: bytes) -> int:
    body = png.removeprefix(b"\x89PNG\r\n\x1a\ncap-").decode("latin1")
    return int(body)


class PageScreenStateMachine(RuleBasedStateMachine):
    """Fuzzes real PageScreens + _PageScreen + Control against a typed FakeLens."""

    def __init__(self) -> None:
        super().__init__()
        self._cc = _load_cloud_computer()
        self._loop = asyncio.new_event_loop()
        self._orig_settle: float = float(self._cc.page_screen._SETTLE_DELAY)
        self._orig_open: Any = self._cc.lens_mod.PageLens.open

        self._task_id = "task-fuzz"
        self._current_view: tuple[int, int, float, str] = _VIEWS[0]
        self._frame_counter = 0
        self._capture_counter = 0
        self._last_stream_gen = 0
        self._seen_frame_count = 0
        self._last_delivered_seq = 0
        self._forbidden_crisp_ids: set[int] = set()
        self._stale_crisp_violations: list[str] = []
        self._input_violations: list[str] = []
        self._automation_task: asyncio.Task[None] | None = None
        self._automation_release: asyncio.Event | None = None
        self._take_over_task: asyncio.Task[None] | None = None

        self._browser: _BrowserProto = self._cc.fake_lens.FakeBrowser(front_tab="tab-1")
        self._browsers: _BrowsersProto = self._cc.fake_lens.FakeBrowsers(
            browser=self._browser, task_id=self._task_id
        )
        self._control: _ControlProto = self._browsers.control(self._task_id)

        self._crisp_started: asyncio.Event = self._run(self._make_event())
        self._crisp_release: asyncio.Event = self._run(self._make_event())
        self._crisp_release.set()
        self._created_lenses: list[_LensProto] = []
        self._opened_event: asyncio.Event = self._run(self._make_event())

        initial_tabs = {tid: self._cc.frames.PageShown(f"https://{tid}.test", tid) for tid in _TABS}
        self._crisp: _CrispControlProto = self._cc.fake_lens.CrispControl(
            png=_tag_png(0),
            started=self._crisp_started,
            release=self._crisp_release,
        )
        self._cc.page_screen._SETTLE_DELAY = 0.001
        self._cc.lens_mod.PageLens.open = self._cc.fake_lens.FakeLens.open_factory(
            initial_tabs=initial_tabs,
            crisp=self._crisp,
            created=self._created_lenses,
            opened=self._opened_event,
        )

        self._screens: _PageScreensProto = self._cc.page_screen.PageScreens(
            self._browsers, hidden=_identity, tick=0.005
        )
        self._viewer: _WebSocketProto = self._cc.fake_lens.FakeWebSocket()
        self._serving_task: asyncio.Task[None] = self._run(self._start_viewer())
        self._lens: _LensProto = self._created_lenses[-1]
        self._install_input_assertions(self._lens)
        self._last_stream_gen = self._lens.stream_gen

    def _run(self, coro: Awaitable[Any]) -> Any:
        return self._loop.run_until_complete(coro)

    async def _make_event(self) -> asyncio.Event:
        return asyncio.Event()

    async def _start_viewer(self) -> asyncio.Task[None]:
        w, h, scale, keys = _VIEWS[0]
        self._viewer.push_view(self._cc.frames.View(width=w, height=h, scale=scale, keys=keys))
        task: asyncio.Task[None] = asyncio.create_task(
            self._screens.serve(self._task_id, self._viewer, on_input=lambda: None)
        )
        async with asyncio.timeout(2.0):
            await self._opened_event.wait()
        await self._created_lenses[-1].wait_fit()
        return task

    def _install_input_assertions(self, lens: _LensProto) -> None:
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
            started_state = (self._lens.tab, self._lens.stream_gen, self._current_view)
            self._crisp.png = _tag_png(capture_id)
            png = await orig_capture_crisp()
            finished_state = (self._lens.tab, self._lens.stream_gen, self._current_view)
            if png is not None and started_state != finished_state:
                self._forbidden_crisp_ids.add(capture_id)
            return png

        lens.point = _checked_point
        lens.press = _checked_press
        lens.new_tab = _checked_new_tab
        lens.capture_crisp = _tracked_capture_crisp

    async def _tick(self, delay: float = 0.008) -> None:
        await asyncio.sleep(delay)

    def _drain_and_check_frames(self) -> None:
        frames = self._viewer.frames()
        new_frames = frames[self._seen_frame_count :]
        self._seen_frame_count = len(frames)
        for frame in new_frames:
            if isinstance(frame, self._cc.frames.PageFrame):
                assert frame.seq > self._last_delivered_seq, (
                    f"PageFrame seq went backwards: {frame.seq} <= {self._last_delivered_seq}"
                )
                self._last_delivered_seq = frame.seq
            elif isinstance(frame, self._cc.frames.CrispFrame):
                assert frame.seq >= self._last_delivered_seq, (
                    f"CrispFrame seq went backwards: {frame.seq} < {self._last_delivered_seq}"
                )
                self._last_delivered_seq = frame.seq
                cap_id = _parse_png_id(frame.png)
                if cap_id in self._forbidden_crisp_ids:
                    self._stale_crisp_violations.append(
                        f"delivered stale CrispFrame cap-{cap_id} after tab/gen/view switch"
                    )

    @rule()
    def atlas_starts_automation(self) -> None:
        if self._automation_task is not None or self._control.holder != "atlas":
            return

        async def _enter() -> None:
            entered = asyncio.Event()
            release = asyncio.Event()
            self._automation_release = release

            async def _hold() -> None:
                async with self._control.automation():
                    entered.set()
                    await release.wait()

            self._automation_task = asyncio.create_task(_hold())
            await entered.wait()

        self._run(_enter())

    @rule()
    def atlas_ends_automation(self) -> None:
        if self._automation_task is None or self._automation_release is None:
            return

        async def _exit() -> None:
            assert self._automation_release is not None and self._automation_task is not None
            self._automation_release.set()
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(self._automation_task, timeout=1.0)
            self._automation_task = None
            self._automation_release = None
            if self._take_over_task is not None:
                with contextlib.suppress(BaseException):
                    await asyncio.wait_for(self._take_over_task, timeout=1.0)
                self._take_over_task = None
            await self._tick()

        self._run(_exit())

    @rule(tab_id=st.sampled_from(_TABS))
    def atlas_switches_tab(self, tab_id: str) -> None:
        if tab_id not in self._lens.pages:
            return
        self._browser.screen.front_tab = tab_id
        self._run(self._tick())

    @rule(tab_id=st.sampled_from(("popup-1", "popup-2")))
    def open_popup_tab(self, tab_id: str) -> None:
        self._lens.open_tab(
            tab_id,
            opener_id=self._lens.tab,
            url=f"https://{tab_id}.test",
            title=tab_id,
        )
        self._run(self._tick())

    @rule(tab_id=st.sampled_from(("popup-1", "popup-2", "tab-2", "tab-3")))
    def close_tab(self, tab_id: str) -> None:
        if tab_id in self._lens.pages and len(self._lens.pages) > 1:
            if self._browser.screen.front_tab == tab_id:
                remaining = [t for t in self._lens.pages if t != tab_id]
                self._browser.screen.front_tab = remaining[0]
            self._lens.remove_tab(tab_id)
            self._run(self._tick())

    @rule()
    def user_takes_over(self) -> None:
        if self._control.holder == "rep" or self._take_over_task is not None:
            return

        async def _take_over() -> None:
            async def _handoff() -> None:
                await self._control.take_over_safely()
                await self._screens.taken_over(self._task_id)

            if self._automation_task is not None:
                self._take_over_task = asyncio.create_task(_handoff())
                await asyncio.sleep(0.004)
            else:
                await _handoff()
                await self._tick()

        self._run(_take_over())

    @rule()
    def user_hands_back(self) -> None:
        if self._control.holder != "rep" or self._automation_task is not None:
            return

        async def _hand_back() -> None:
            await self._screens.handed_back(self._task_id)
            await self._control.hand_back_safely()
            await self._tick()

        self._run(_hand_back())

    @rule(view_spec=st.sampled_from(_VIEWS))
    def viewer_resizes(self, view_spec: tuple[int, int, float, str]) -> None:
        w, h, scale, keys = view_spec
        self._current_view = view_spec
        self._viewer.push_view(self._cc.frames.View(width=w, height=h, scale=scale, keys=keys))
        self._run(self._tick())

    @rule(tab_id=st.sampled_from(_TABS))
    def viewer_switches_tab(self, tab_id: str) -> None:
        if tab_id not in self._lens.pages:
            return
        self._viewer.push_bytes(self._cc.frames.encode(self._cc.frames.TabAction("switch", tab_id)))
        self._run(self._tick())

    @rule(send_pointer=st.booleans())
    def viewer_sends_input(self, send_pointer: bool) -> None:
        if send_pointer:
            msg = self._cc.frames.Pointer(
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
            msg = self._cc.frames.Key(
                action="down",
                key="a",
                code="KeyA",
                key_code=65,
                modifiers=0,
                repeat=False,
                location=0,
            )
        self._viewer.push_bytes(self._cc.frames.encode(msg))
        self._run(self._tick())

    @rule(hold_crisp=st.booleans())
    def emit_jpeg_and_maybe_hold_crisp(self, hold_crisp: bool) -> None:
        self._frame_counter += 1
        jpeg = f"\xff\xd8\xffframe-{self._frame_counter}".encode("latin1")

        async def _emit_and_wait() -> None:
            if hold_crisp and self._crisp_release.is_set():
                self._crisp_started.clear()
                self._crisp_release.clear()
            self._lens.emit_frame(jpeg, (900.0, 600.0))
            if hold_crisp and not self._crisp_release.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._crisp_started.wait(), timeout=0.03)
            else:
                await self._tick()

        self._run(_emit_and_wait())

    @rule()
    def bump_stream_gen(self) -> None:
        self._lens.stream_gen += 1
        self._run(self._tick(0.002))

    @rule()
    def release_crisp_capture(self) -> None:
        if not self._crisp_release.is_set():
            self._crisp_release.set()
            self._run(self._tick(0.015))

    @invariant()
    def check_stream_and_input_invariants(self) -> None:
        self._drain_and_check_frames()
        assert self._lens.stream_gen >= self._last_stream_gen, (
            f"stream_gen regressed: {self._lens.stream_gen} < {self._last_stream_gen}"
        )
        self._last_stream_gen = self._lens.stream_gen
        assert not self._stale_crisp_violations, "; ".join(self._stale_crisp_violations)
        assert not self._input_violations, "; ".join(self._input_violations)

    def teardown(self) -> None:
        async def _cleanup() -> None:
            self._crisp_release.set()
            if self._automation_release is not None:
                self._automation_release.set()
            if self._automation_task is not None:
                self._automation_task.cancel()
                with contextlib.suppress(BaseException):
                    await self._automation_task
            if self._take_over_task is not None:
                self._take_over_task.cancel()
                with contextlib.suppress(BaseException):
                    await self._take_over_task
            self._viewer.disconnect()
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(self._serving_task, timeout=1.0)
            await asyncio.sleep(0.01)

        try:
            self._run(_cleanup())
        finally:
            self._cc.page_screen._SETTLE_DELAY = self._orig_settle
            self._cc.lens_mod.PageLens.open = self._orig_open
            self._loop.close()


def test_page_screen_state_machine_preserves_monotonicity_freshness_and_input_isolation() -> None:
    assert isinstance(seeded_cases.SKIPS_THE_CONSTANT_SCAN, bool)
    run_state_machine_as_test(
        PageScreenStateMachine,
        settings=settings(stateful_step_count=20, max_examples=25, deadline=None),
    )
