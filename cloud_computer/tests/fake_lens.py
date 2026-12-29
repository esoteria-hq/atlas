"""Typed fakes for PageLens, Browsers, Browser, CDPClient, and WebSocket in PageScreen tests."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from cdp_use import CDPClient
from starlette.types import Message
from starlette.websockets import WebSocket

from cloud_computer.browser import Browser
from cloud_computer.browser_downloads import Transfers
from cloud_computer.browser_screen import BrowserScreen
from cloud_computer.browsers import Browsers
from cloud_computer.owned_browser import Gap
from cloud_computer.page_screen_frames import (
    CrispFrame,
    MediaOp,
    MediaShown,
    PageFrame,
    PageShown,
    Pointer,
    ToViewer,
    View,
    decode_to_viewer,
    encode,
)
from cloud_computer.page_screen_keys import ChromeKey
from cloud_computer.page_screen_lens import Fit, PageLens, Sight
from cloud_computer.screen import Control


class RecordingCDPClient(CDPClient):
    """Typed CDPClient double recording raw CDP calls without opening a network socket."""

    def __init__(self, *, screenshot_png: bytes | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.screenshot_png = screenshot_png
        self.stopped = False
        self._session_counter = 0

    @property
    def methods(self) -> list[str]:
        return [method for method, _ in self.calls]

    async def send_raw(
        self,
        method: str,
        params: Any | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        del session_id
        recorded: dict[str, Any] = (
            dict(cast(dict[str, Any], params)) if isinstance(params, dict) else {}
        )
        self.calls.append((method, recorded))
        if method == "Target.attachToTarget":
            self._session_counter += 1
            return {"sessionId": f"sess-{self._session_counter}"}
        if method == "Page.captureScreenshot" and self.screenshot_png is not None:
            return {"data": base64.b64encode(self.screenshot_png).decode("ascii")}
        return {}

    async def stop(self) -> None:
        self.stopped = True


class FakeTransfers(Transfers):
    """Typed Transfers double that records reasserts without touching disk."""

    def __init__(self, downloads_dir: Path | None = None) -> None:
        self.downloads = downloads_dir or Path("/tmp/fake-downloads")
        self.reassert_count = 0

    async def reassert(self) -> None:
        self.reassert_count += 1


class FakeBrowserScreen(BrowserScreen):
    """Typed BrowserScreen double exposing devtools_socket, front_tab, and layout."""

    def __init__(
        self,
        *,
        devtools_socket: str = "ws://fake-chrome/devtools/browser",
        front_tab: str | None = "tab-1",
        layout: tuple[int, int, float] | None = (1280, 800, 1.0),
    ) -> None:
        self._devtools_socket = devtools_socket
        self._front_tab = front_tab
        self._layout = layout
        self.brought_to_front: list[str] = []
        self.laid_out_again: list[str] = []

    @property
    def devtools_socket(self) -> str:
        return self._devtools_socket

    @devtools_socket.setter
    def devtools_socket(self, value: str) -> None:
        self._devtools_socket = value

    @property
    def front_tab(self) -> str | None:
        return self._front_tab

    @front_tab.setter
    def front_tab(self, value: str | None) -> None:
        self._front_tab = value

    @property
    def layout(self) -> tuple[int, int, float] | None:
        return self._layout

    @layout.setter
    def layout(self, value: tuple[int, int, float] | None) -> None:
        self._layout = value

    async def bring_to_front(self, target_id: str) -> None:
        self.brought_to_front.append(target_id)
        self._front_tab = target_id

    async def lay_out_again(self, target_id: str) -> None:
        self.laid_out_again.append(target_id)


class FakeBrowser(Browser):
    """Typed Browser double carrying FakeBrowserScreen and FakeTransfers."""

    def __init__(
        self,
        *,
        front_tab: str | None = "tab-1",
        layout: tuple[int, int, float] | None = (1280, 800, 1.0),
        devtools_socket: str = "ws://fake-chrome/devtools/browser",
    ) -> None:
        self.screen: FakeBrowserScreen = FakeBrowserScreen(
            devtools_socket=devtools_socket, front_tab=front_tab, layout=layout
        )
        self.transfers: FakeTransfers = FakeTransfers()


class FakeBrowsers(Browsers):
    """Typed Browsers double holding per-task Control and FakeBrowser instances."""

    def __init__(self, *, browser: FakeBrowser | None = None, task_id: str | None = "t1") -> None:
        self.proxy = None
        self._fake_controls: dict[str | None, Control] = {}
        self._fake_browsers: dict[str | None, FakeBrowser] = {}
        self._fake_shown: dict[str | None, bool] = {}
        self.gap_free = True
        self.opened_for_viewer: list[str | None] = []
        self.arrived_for_viewer: list[str | None] = []
        if browser is not None:
            self._fake_browsers[task_id] = browser

    def set_browser(self, task_id: str | None, browser: FakeBrowser | None) -> None:
        if browser is None:
            self._fake_browsers.pop(task_id, None)
        else:
            self._fake_browsers[task_id] = browser

    def set_shown(self, task_id: str | None, value: bool) -> None:
        self._fake_shown[task_id] = value

    def control(self, task_id: str | None) -> Control:
        found = self._fake_controls.get(task_id)
        if found is None:
            found = Control()
            self._fake_controls[task_id] = found
        return found

    def chrome_of(self, task_id: str | None) -> Browser | None:
        return self._fake_browsers.get(task_id)

    def browser_of(self, task_id: str | None) -> Browser | None:
        return self._fake_browsers.get(task_id)

    def shown(self, task_id: str | None) -> bool:
        return self._fake_shown.get(task_id, False)

    async def open_for_a_viewer(self, task_id: str | None) -> None:
        self.opened_for_viewer.append(task_id)

    async def viewer_arrived(self, task_id: str | None) -> None:
        self.arrived_for_viewer.append(task_id)

    def between_steps(
        self, task_id: str | None, *, wait: bool = True
    ) -> AbstractAsyncContextManager[Gap]:
        del task_id, wait

        @asynccontextmanager
        async def _gap() -> AsyncGenerator[Gap]:
            yield Gap(None, free=self.gap_free)

        return _gap()


@dataclass
class CrispControl:
    """Deterministic control over FakeLens.capture_crisp responses and async gating."""

    png: bytes | None = b"\x89PNG\r\n\x1a\ncrisp-default"
    started: asyncio.Event | None = None
    release: asyncio.Event | None = None
    on_start: Callable[[], None] | None = None
    calls: int = 0
    called: asyncio.Event = field(default_factory=asyncio.Event)
    _queue: list[bytes | None] = field(default_factory=lambda: list[bytes | None]())

    def enqueue(self, png: bytes | None) -> None:
        self._queue.append(png)

    def next_png(self) -> bytes | None:
        if self._queue:
            return self._queue.pop(0)
        return self.png

    async def wait_calls(self, count: int) -> None:
        async with asyncio.timeout(2.0):
            while self.calls < count:
                self.called.clear()
                await self.called.wait()


class FakeLens(PageLens):
    """Typed PageLens double recording aims, frames, tabs, crisp captures, and input."""

    def __init__(
        self,
        chrome: Browser,
        on_frame: Callable[[bytes, tuple[float, float]], None],
        on_opened: Callable[[str, str | None], None],
        on_closed: Callable[[str, str | None], None],
        *,
        initial_tabs: dict[str, PageShown] | None = None,
        crisp: CrispControl | None = None,
        on_detached: Callable[[], None] | None = None,
        on_dialog: Callable[[str, str, str, bool], None] | None = None,
        on_file_chooser: Callable[[bool, bool], None] | None = None,
        on_download_begin: Callable[[str, str], None] | None = None,
        on_download_progress: Callable[[str, str, int, int], None] | None = None,
        pane_download_dir: Callable[[], str] | None = None,
    ) -> None:
        super().__init__(
            chrome,
            RecordingCDPClient(),
            on_frame,
            on_opened,
            on_closed,
            on_detached=on_detached,
            on_dialog=on_dialog,
            on_file_chooser=on_file_chooser,
            on_download_begin=on_download_begin,
            on_download_progress=on_download_progress,
            pane_download_dir=pane_download_dir,
        )
        tabs = initial_tabs or {"tab-1": PageShown("https://example.test", "Example")}
        for tid, page in tabs.items():
            self.pages[tid] = None
            self.addresses[tid] = page
        self._frame_cb = on_frame
        self._opened_cb = on_opened
        self._closed_cb = on_closed
        self._detached_cb = on_detached
        self.crisp = crisp or CrispControl()
        self._lost = False
        self._fake_fit: Fit | None = None
        self._fake_sight: Sight | None = None
        self.aims: list[Sight] = []
        self.aimed_event = asyncio.Event()
        self.points: list[tuple[Pointer, float, float]] = []
        self.keys: list[ChromeKey] = []
        self.texts: list[str] = []
        self.navs: list[str] = []
        self.closed = False
        self._new_tab_counter = 0
        self.stream_gen: int = 0

    @property
    def lost(self) -> bool:
        return self._lost

    @lost.setter
    def lost(self, value: bool) -> None:
        self._lost = value

    @property
    def fit(self) -> Fit | None:
        return self._fake_fit

    async def aim(self, sight: Sight, *, layout: tuple[int, int, float] | None = None) -> None:
        del layout
        before = self._fake_sight
        tab_changed = sight.tab != self.tab
        if tab_changed:
            if sight.tab is None or sight.tab not in self.pages:
                self.tab = None
                self._fake_sight = None
                self._fake_fit = None
                return
            self.tab = sight.tab
            before = None
        needs_restart = before is None or sight.picture != before.picture or sight.fit != before.fit
        self._fake_fit = sight.fit
        if needs_restart:
            self.stream_gen += 1
        self._fake_sight = sight
        self.aims.append(sight)
        self.aimed_event.set()

    async def shown(self) -> PageShown | None:
        if self.tab is None:
            return None
        return self.addresses.get(self.tab)

    async def media_state(self) -> MediaShown:
        return MediaShown(False, False, False)

    async def capture_crisp(self) -> bytes | None:
        if self.tab is None or self.dialog_open:
            return None
        self.crisp.calls += 1
        self.crisp.called.set()
        if self.crisp.on_start is not None:
            self.crisp.on_start()
        async with self._picturing:
            if self.crisp.started is not None:
                self.crisp.started.set()
            if self.crisp.release is not None:
                await self.crisp.release.wait()
        return self.crisp.next_png()

    async def point(
        self, pointer: Pointer, x: float, y: float, *, modifiers: int | None = None
    ) -> None:
        del modifiers
        async with self._picturing:
            pass
        self.points.append((pointer, x, y))

    async def press(self, key: ChromeKey) -> None:
        self.keys.append(key)

    async def insert(self, text: str) -> None:
        self.texts.append(text)

    async def selection(self, *, cut: bool) -> str:
        del cut
        return ""

    async def go(self, url: str) -> None:
        self.navs.append(url)

    async def move(self, action: str) -> None:
        self.navs.append(action)

    async def new_tab(self, url: str = "about:blank") -> str | None:
        self._new_tab_counter += 1
        tid = f"new-tab-{self._new_tab_counter}"
        self.open_tab(tid, opener_id=self.tab, url=url or "about:blank", title="New Tab")
        return tid

    async def close_tab(self, target_id: str) -> None:
        if target_id in self.pages and len(self.pages) > 1:
            self.remove_tab(target_id)

    async def answer_dialog(self, *, accept: bool, text: str = "") -> None:
        del accept, text
        self.dialog_open = False

    async def dismiss_dialog(self) -> None:
        self.dialog_open = False

    async def find(self, query: str, *, forward: bool = True) -> None:
        del query, forward

    async def set_zoom(self, level: float) -> None:
        del level

    async def attach_files(self, paths: list[str]) -> bool:
        del paths
        return False

    async def media_action(self, action: MediaOp) -> MediaShown:
        del action
        return MediaShown(False, False, False)

    async def cursor_at(self, x: float, y: float) -> str:
        del x, y
        return "default"

    async def close(self) -> None:
        self.closed = True
        self.tab = None
        self._fake_sight = None
        self._fake_fit = None

    def emit_frame(self, jpeg: bytes, page: tuple[float, float] = (900.0, 600.0)) -> None:
        self._frame_cb(jpeg, page)

    def open_tab(
        self,
        target_id: str,
        *,
        opener_id: str | None = None,
        url: str = "https://example.test",
        title: str = "Tab",
    ) -> None:
        if target_id not in self.pages:
            self.pages[target_id] = opener_id
            self.addresses[target_id] = PageShown(url, title)
            self._opened_cb(target_id, opener_id)

    def remove_tab(self, target_id: str) -> None:
        if target_id in self.pages:
            opener = self.pages.pop(target_id)
            self.addresses.pop(target_id, None)
            if target_id == self.tab:
                self.tab = None
                self._fake_sight = None
                self._fake_fit = None
            self._closed_cb(target_id, opener)

    def detach(self) -> None:
        self.tab = None
        self._fake_sight = None
        self._fake_fit = None
        if self._detached_cb is not None:
            self._detached_cb()

    async def wait_aims(self, count: int) -> None:
        async with asyncio.timeout(2.0):
            while len(self.aims) < count:
                self.aimed_event.clear()
                await self.aimed_event.wait()

    async def wait_tab(self, tab_id: str) -> None:
        async with asyncio.timeout(2.0):
            while self.tab != tab_id:
                self.aimed_event.clear()
                await self.aimed_event.wait()

    async def wait_fit(self) -> None:
        async with asyncio.timeout(2.0):
            while self.fit is None:
                self.aimed_event.clear()
                await self.aimed_event.wait()

    @classmethod
    def open_factory(
        cls,
        *,
        initial_tabs: dict[str, PageShown] | None = None,
        crisp: CrispControl | None = None,
        created: list[FakeLens] | None = None,
        opened: asyncio.Event | None = None,
    ) -> Callable[..., Any]:
        """Build an async PageLens.open replacement that records every opened FakeLens."""

        async def _open(
            chrome: Browser,
            on_frame: Callable[[bytes, tuple[float, float]], None],
            on_opened: Callable[[str, str | None], None],
            on_closed: Callable[[str, str | None], None],
            *,
            on_detached: Callable[[], None] | None = None,
            on_dialog: Callable[[str, str, str, bool], None] | None = None,
            on_file_chooser: Callable[[bool, bool], None] | None = None,
            on_download_begin: Callable[[str, str], None] | None = None,
            on_download_progress: Callable[[str, str, int, int], None] | None = None,
            pane_download_dir: Callable[[], str] | None = None,
        ) -> FakeLens:
            lens = cls(
                chrome,
                on_frame,
                on_opened,
                on_closed,
                initial_tabs=initial_tabs,
                crisp=crisp,
                on_detached=on_detached,
                on_dialog=on_dialog,
                on_file_chooser=on_file_chooser,
                on_download_begin=on_download_begin,
                on_download_progress=on_download_progress,
                pane_download_dir=pane_download_dir,
            )
            if created is not None:
                created.append(lens)
            if opened is not None:
                opened.set()
            return lens

        return _open


class FakeWebSocket(WebSocket):
    """Typed Starlette WebSocket double capturing binary server frames and feeding client input."""

    def __init__(self) -> None:
        async def _noop_receive() -> Message:
            return {"type": "websocket.disconnect"}

        async def _noop_send(message: Message) -> None:
            del message

        super().__init__(
            {
                "type": "websocket",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "scheme": "ws",
                "path": "/screen",
                "raw_path": b"/screen",
                "query_string": b"",
                "headers": [],
            },
            _noop_receive,
            _noop_send,
        )
        self._incoming: asyncio.Queue[Message] = asyncio.Queue()
        self.sent: list[bytes] = []
        self.closed_code: int | None = None
        self._sent_event = asyncio.Event()

    def push_bytes(self, data: bytes) -> None:
        self._incoming.put_nowait({"type": "websocket.receive", "bytes": data})

    def push_view(self, view: View) -> None:
        self.push_bytes(encode(view))

    def disconnect(self) -> None:
        self._incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})

    async def receive(self) -> Message:
        return await self._incoming.get()

    async def send_bytes(self, data: bytes) -> None:
        self.sent.append(data)
        self._sent_event.set()

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        del reason
        self.closed_code = code

    def decoded(self) -> list[ToViewer]:
        out: list[ToViewer] = []
        for raw in self.sent:
            msg = decode_to_viewer(raw)
            if msg is not None:
                out.append(msg)
        return out

    def frames(self) -> list[PageFrame | CrispFrame]:
        return [m for m in self.decoded() if isinstance(m, (PageFrame, CrispFrame))]

    async def wait_frames(self, count: int) -> list[PageFrame | CrispFrame]:
        async with asyncio.timeout(2.0):
            while len(self.frames()) < count:
                self._sent_event.clear()
                await self._sent_event.wait()
        return self.frames()
