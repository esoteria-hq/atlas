"""The Screen on the user's own computer: the page in front of a task's Atlas's Chrome, live, to
every viewer of the task, and the user's input back while they hold it
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).

Per task with at least one viewer, one follower looks every TICK at what the viewers should see
(`Sight`: which Chrome, which tab, which layout) and aims one connection of its own at it
(`PageLens`, beside browser-use's, so pictures never queue in front of Atlas's own calls). So the
picture follows Chrome starting again and Atlas's tabs without the viewer's socket closing for it.

A viewer never selects the task's browser, so it never keeps one from freezing or blocks a dead
one's restart. Arriving while the task's Chrome is closed, it starts it on its last page with
nothing holding it. While one watches, the task's Chrome closes after the ordinary idle time
instead of as its run ends (`watched`,
docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md).
"""

import asyncio
import contextlib
import hashlib
import logging
import sys
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import cast, get_args

from starlette.websockets import WebSocket, WebSocketDisconnect

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browsers import Browsers
from cloud_computer.page_screen_files import PaneDownloads, PaneUploads
from cloud_computer.page_screen_frames import (
    MAX_PNG,
    MAX_TABS,
    MAX_TEXT,
    MAX_URL,
    Button,
    Copied,
    Copy,
    CrispFrame,
    CursorName,
    CursorShown,
    DialogAnswer,
    DialogKind,
    DialogShown,
    DownloadData,
    DownloadRequest,
    DownloadsShown,
    FileChooserShown,
    FileUpload,
    FindInPage,
    FrameRefused,
    GoRefused,
    Key,
    Keys,
    MediaAction,
    MediaShown,
    Nav,
    PageFrame,
    PageShown,
    Pointer,
    Status,
    TabAction,
    TabItem,
    TabsShown,
    Text,
    View,
    ZoomPage,
    decode_from_viewer,
    encode,
)
from cloud_computer.page_screen_keys import chrome_key, pointer_modifiers
from cloud_computer.page_screen_lens import (
    NARROWEST as NARROWEST,
)
from cloud_computer.page_screen_lens import (
    SHARPEST as SHARPEST,
)
from cloud_computer.page_screen_lens import (
    Fit,
    PageLens,
    Sight,
)
from cloud_computer.page_screen_lens import (
    pane_fit as pane_fit,
)
from cloud_computer.page_screen_lens import (
    picture_box as picture_box,
)
from cloud_computer.page_screen_media import cut_to as _cut_to
from cloud_computer.page_screen_media import openable as openable

_LOG = logging.getLogger(__name__)

TICK = 0.25
CLOSES_UNREADABLE = 4400
_SHAPES_KEPT = 64
_SETTLE_DELAY = 0.35
_CURSOR_INTERVAL = 0.08
_VALID_CURSORS: frozenset[str] = frozenset(get_args(CursorName))

type Input = (
    Pointer
    | Key
    | Text
    | Copy
    | Nav
    | TabAction
    | DialogAnswer
    | FindInPage
    | ZoomPage
    | FileUpload
    | DownloadRequest
    | MediaAction
)

_RESTORE_WAITS_AT_MOST = 60.0


class PageScreens:
    def __init__(
        self,
        browsers: Browsers,
        *,
        hidden: Callable[[str], str],
        platform: str = sys.platform,
        tick: float = TICK,
    ) -> None:
        self._browsers = browsers
        self._hidden = hidden
        self._keys: Keys = "mac" if platform == "darwin" else "pc"
        self._tick = tick
        self._screens: dict[str | None, _PageScreen] = {}
        self._leaving: dict[str | None, tuple[_PageScreen, asyncio.Task[None]]] = {}

    def watched(self, task_id: str | None) -> bool:
        return task_id in self._screens

    async def taken_over(self, task_id: str | None) -> None:
        if (screen := self._screens.get(task_id)) is not None:
            await screen.taken_over()

    async def serve(
        self, task_id: str | None, viewer: WebSocket, *, on_input: Callable[[], None]
    ) -> None:
        """Stream the task's page to the accepted `viewer` until it leaves; a message it can't
        have sent closes it CLOSES_UNREADABLE. Input reaches the page only while the user holds
        the task."""
        screen = self._screens.get(task_id)
        if screen is None:
            screen = self._screens[task_id] = self._kept(task_id) or _PageScreen(
                task_id, self._browsers, self._hidden, self._keys, self._tick
            )
        watcher = _Viewer(viewer)
        screen.join(watcher)
        sending = asyncio.create_task(watcher.send())
        try:
            while not sending.done():
                receiving = asyncio.create_task(viewer.receive())
                done, _ = await asyncio.wait(
                    {sending, receiving}, return_when=asyncio.FIRST_COMPLETED
                )
                if sending in done:
                    receiving.cancel()
                    with contextlib.suppress(BaseException):
                        await receiving
                    return
                message = receiving.result()
                if message["type"] == "websocket.disconnect":
                    return
                data = message.get("bytes")
                try:
                    if data is None:
                        raise FrameRefused("the Screen's messages are binary")
                    said = decode_from_viewer(data)
                except FrameRefused:
                    sending.cancel()
                    with contextlib.suppress(BaseException):
                        await sending
                    await viewer.close(code=CLOSES_UNREADABLE)
                    return
                if isinstance(said, View):
                    watcher.keys = said.keys
                    screen.viewed(said)
                elif said is not None and (
                    isinstance(said, DownloadRequest) or self._browsers.control(task_id).may_input
                ):
                    on_input()
                    screen.put(said, watcher)
        except WebSocketDisconnect:
            return
        finally:
            sending.cancel()
            with contextlib.suppress(BaseException):
                await sending
            if screen.leave(watcher):
                self._screens.pop(task_id, None)
                leaving = self._leaving[task_id] = (screen, asyncio.create_task(screen.stop()))
                leaving[1].add_done_callback(lambda _: self._stopped(task_id, leaving))

    def _kept(self, task_id: str | None) -> "_PageScreen | None":
        """The screen whose last viewer just left, while it may still wait for a gap between
        Atlas's steps to give Atlas its layout back: a new viewer keeps it, the layout the pane's
        again, rather than wait for that gap."""
        if (leaving := self._leaving.pop(task_id, None)) is None:
            return None
        screen, stopping = leaving
        stopping.cancel()
        screen.resume_after(stopping)
        return screen

    def _stopped(
        self, task_id: str | None, leaving: "tuple[_PageScreen, asyncio.Task[None]]"
    ) -> None:
        if self._leaving.get(task_id) is leaving:
            del self._leaving[task_id]
        stopping = leaving[1]
        if not stopping.cancelled() and (failed := stopping.exception()):
            _LOG.debug("The Screen's follower didn't stop cleanly", exc_info=failed)

    async def sync_active_tab(self, task_id: str | None) -> None:
        """Before private-field checks, Show, or Hide: dismiss any open JS dialog and move Atlas's
        front tab to the tab the user was working in."""
        if screen := self._screens.get(task_id):
            await screen.sync_active_tab()

    async def handed_back(self, task_id: str | None) -> None:
        """The user handed the task back: the page takes Atlas's pixel ratio, and Atlas works on
        from the tab the pane showed last. Call before the engine hears of it."""
        if screen := self._screens.get(task_id):
            await screen.handed_back()


@dataclass(eq=False)
class _Viewer:
    socket: WebSocket
    keys: Keys = "pc"
    frame: bytes | None = None

    def __post_init__(self) -> None:
        self._said: deque[bytes] = deque()
        self._ready = asyncio.Event()

    def show(self, frame: bytes) -> None:
        self.frame = frame
        self._ready.set()

    def say(self, message: bytes) -> None:
        self._said.append(message)
        self._ready.set()

    async def send(self) -> None:
        while True:
            await self._ready.wait()
            self._ready.clear()
            while self._said:
                await self.socket.send_bytes(self._said.popleft())
            if self.frame is not None:
                frame, self.frame = self.frame, None
                await self.socket.send_bytes(frame)


_DIALOG_KINDS: dict[str, DialogKind] = {
    "alert": "alert",
    "confirm": "confirm",
    "prompt": "prompt",
    "beforeunload": "beforeunload",
}


class _PageScreen:
    _last: bytes | None = None
    _last_crisp: bytes | None = None
    _last_frame_key: tuple[int, tuple[float, float], bytes] | None = None
    _last_crisp_digest: bytes | None = None

    def __init__(
        self,
        task_id: str | None,
        browsers: Browsers,
        hidden: Callable[[str], str],
        keys: Keys,
        tick: float,
    ) -> None:
        self._task_id = task_id
        self._browsers = browsers
        self._hidden = hidden
        self._keys: Keys = keys
        self._tick = tick
        self._viewers: set[_Viewer] = set()
        self._view: View | None = None
        self._user_tab: str | None = None
        self._lens: PageLens | None = None
        self._status: Status | None = None
        self._page: PageShown | None = None
        self._tabs: TabsShown | None = None
        self._dialog: DialogShown | None = None
        self._file_chooser: FileChooserShown | None = None
        self._downloads: DownloadsShown | None = None
        self._media: MediaShown | None = None
        self._pane_downloads = PaneDownloads()
        self._uploads = PaneUploads()
        self._opens_chrome = True
        self._seq = 0
        self._settle_task: asyncio.Task[None] | None = None
        self._capturing_crisp = False
        self._cursor: CursorName = "default"
        self._cursor_at_time = 0.0
        self._shapes: OrderedDict[int, tuple[float, float]] = OrderedDict()
        self._input: deque[tuple[Input, _Viewer]] = deque()
        self._held_keys: dict[str, tuple[Key, Keys]] = {}
        self._held_buttons: dict[Button, tuple[float, float]] = {}
        self._has_input = asyncio.Event()
        self._nudged = asyncio.Event()
        self._aiming = asyncio.Lock()
        self._tasks = self._started()

    def _started(self) -> list[asyncio.Task[None]]:
        return [asyncio.create_task(self._follow()), asyncio.create_task(self._work())]

    def resume_after(self, stopping: asyncio.Task[None]) -> None:
        """Follow the page again once `stopping`, cancelled, has let go."""

        async def resume() -> None:
            await asyncio.wait([stopping])
            self._tasks = self._started()

        self._tasks = [asyncio.create_task(resume())]

    def join(self, viewer: _Viewer) -> None:
        self._viewers.add(viewer)
        if self._status is not None:
            viewer.say(encode(self._status))
        if self._page is not None:
            viewer.say(encode(self._page))
        if self._tabs is not None:
            viewer.say(encode(self._tabs))
        if self._dialog is not None and self._dialog.open:
            viewer.say(encode(self._dialog))
        if self._file_chooser is not None and self._file_chooser.open:
            viewer.say(encode(self._file_chooser))
        if self._downloads is not None and self._downloads.downloads:
            viewer.say(encode(self._downloads))
        if self._media is not None and self._media.has_media:
            viewer.say(encode(self._media))
        self._opens_chrome = True
        if (frame := self._last_crisp or self._last) is not None:
            viewer.show(frame)
        self._nudged.set()

    def leave(self, viewer: _Viewer) -> bool:
        self._viewers.discard(viewer)
        return not self._viewers

    def viewed(self, view: View) -> None:
        if view != self._view:
            self._cancel_settle()
            self._last_crisp = self._last_crisp_digest = self._last_frame_key = None
        self._view = view
        self._nudged.set()

    async def taken_over(self) -> None:
        with contextlib.suppress(Exception):
            async with self._aiming:
                await self._look()

    def put(self, said: Input, viewer: _Viewer) -> None:
        if (
            isinstance(said, Pointer)
            and self._input
            and isinstance(last := self._input[-1][0], Pointer)
        ):
            if said.action == "move" and last.action == "move":
                self._input[-1] = (said, viewer)
                self._has_input.set()
                return
            if (
                said.action == "wheel"
                and last.action == "wheel"
                and said.modifiers == last.modifiers
            ):
                merged = replace(said, dx=last.dx + said.dx, dy=last.dy + said.dy)
                self._input[-1] = (merged, viewer)
                self._has_input.set()
                return
        self._input.append((said, viewer))
        self._has_input.set()

    async def stop(self) -> None:
        self._cancel_settle()
        for each in self._tasks:
            each.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        async with self._aiming:
            if self._lens is not None:
                await self._once_between_steps(self._close_lens)
        self._uploads.close()
        self._pane_downloads.close()

    def _cancel_settle(self) -> None:
        task, self._settle_task = self._settle_task, None
        if task is not None and not task.done():
            task.cancel()

    async def _close_lens(self) -> None:
        self._cancel_settle()
        lens, self._lens = self._lens, None
        if lens is not None:
            await finish_cleanup(lens.close())

    async def _once_between_steps(self, then: Callable[[], Awaitable[None]]) -> None:
        loop = asyncio.get_running_loop()
        until = loop.time() + _RESTORE_WAITS_AT_MOST
        while loop.time() < until:
            async with self._browsers.between_steps(self._task_id, wait=False) as gap:
                if gap.free:
                    await then()
                    return
            await asyncio.sleep(self._tick)
        await then()

    async def sync_active_tab(self) -> None:
        async with self._aiming:
            lens = self._lens
            if lens is None:
                return
            await self._release_held(lens)
            self._tell_cursor("default")
            if lens.dialog_open:
                await lens.dismiss_dialog()
            tab = self._user_tab or lens.tab
            if tab is not None:
                with contextlib.suppress(Exception):
                    await lens.chrome.screen.bring_to_front(tab)

    async def handed_back(self) -> None:
        async with self._aiming:
            lens, tab, self._user_tab = self._lens, self._user_tab, None
            if lens is None:
                self._held_keys.clear()
                self._held_buttons.clear()
                return
            await self._release_held(lens)
            if lens.dialog_open:
                await lens.dismiss_dialog()
            tab = tab or lens.tab
            with contextlib.suppress(Exception):
                fit = self._fit(held=False, layout=lens.chrome.screen.layout)
                await lens.aim(
                    Sight(
                        lens.tab,
                        fit,
                        False,
                        picture_box(self._view, fit),
                    )
                )
            if tab is not None:
                with contextlib.suppress(Exception):
                    await lens.chrome.screen.bring_to_front(tab)

    async def _release_held(self, lens: PageLens) -> None:
        for button, (x, y) in list(self._held_buttons.items()):
            with contextlib.suppress(Exception):
                await lens.point(Pointer(0, 0.0, 0.0, "up", button, 0, 0, 0.0, 0.0), x, y)
        self._held_buttons.clear()
        for key, viewer_keys in list(self._held_keys.values()):
            with contextlib.suppress(Exception):
                released = replace(key, action="up", repeat=False)
                await lens.press(chrome_key(released, viewer=viewer_keys, chrome=self._keys))
        self._held_keys.clear()

    async def _follow(self) -> None:
        while True:
            try:
                async with self._aiming:
                    await self._look()
            except Exception:  # noqa: BLE001 - the next look tries again
                _LOG.debug("The Screen couldn't follow the page", exc_info=True)
            self._nudged.clear()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self._tick):
                    await self._nudged.wait()

    def _fit(self, *, held: bool, layout: tuple[int, int, float] | None = None) -> Fit | None:
        if self._view is None or self._browsers.shown(self._task_id):
            return None
        if held:
            return pane_fit(self._view, min(self._view.scale, SHARPEST))
        atlas_pixel_ratio = layout[2] if layout else 1.0
        return pane_fit(self._view, atlas_pixel_ratio)

    async def _look(self) -> None:
        if self._opens_chrome:
            self._opens_chrome = False
            if self._browsers.chrome_of(self._task_id) is None:
                await self._browsers.open_for_a_viewer(self._task_id)
        chrome = self._browsers.chrome_of(self._task_id)
        if self._lens is not None and (chrome is not self._lens.chrome or self._lens.lost):
            await finish_cleanup(self._lens.close())
            self._lens = None
        if chrome is not None and self._lens is None and chrome.screen.devtools_socket:
            self._lens = await PageLens.open(
                chrome,
                self._framed,
                self._opened,
                self._closed,
                on_detached=self._nudged.set,
                on_dialog=self._on_dialog,
                on_file_chooser=self._on_file_chooser,
                on_download_begin=self._on_download_begin,
                on_download_progress=self._on_download_progress,
                pane_download_dir=self._pane_downloads.folder,
            )
            await self._browsers.viewer_arrived(self._task_id)
        self._tell(Status("live" if self._lens else "closed", self._browsers.shown(self._task_id)))
        if self._lens is None or chrome is None:
            self._last = self._last_crisp = self._last_crisp_digest = self._last_frame_key = None
            self._page = self._tabs = self._dialog = self._media = None
            self._shapes.clear()
            return
        held = self._browsers.control(self._task_id).holder == "rep"
        if held and self._user_tab not in self._lens.pages:
            self._user_tab = chrome.screen.front_tab
        layout = chrome.screen.layout
        lens = self._lens
        fit = self._fit(held=held, layout=layout)
        sight = Sight(
            tab=self._user_tab if held else chrome.screen.front_tab,
            fit=fit,
            focused=held,
            picture=picture_box(self._view, fit),
        )
        if held or (sight.tab == lens.tab and sight.fit == lens.fit):
            await lens.aim(sight, layout=layout)
        else:
            async with self._browsers.between_steps(self._task_id, wait=False) as gap:
                kept = (
                    sight
                    if gap.free
                    else replace(sight, fit=lens.fit if sight.tab == lens.tab else None)
                )
                await lens.aim(kept, layout=layout)
        if (shown := await lens.shown()) is not None:
            self._tell_page(shown)
        self._tell_tabs(lens)
        self._tell_downloads(chrome.transfers)
        self._tell_media(await lens.media_state())

    def _tell_media(self, shown: MediaShown) -> None:
        if shown != self._media:
            self._media = shown
            for viewer in self._viewers:
                viewer.say(encode(shown))

    def _tell_tabs(self, lens: PageLens) -> None:
        items = [
            TabItem(
                tid[:256],
                _cut_to(self._hidden(addr.url), MAX_URL),
                _cut_to(self._hidden(addr.title), MAX_URL),
                tid == lens.tab,
            )
            for tid, addr in list(lens.addresses.items())[:MAX_TABS]
            if tid in lens.pages
        ]
        tabs = TabsShown(items)
        if tabs != self._tabs:
            self._tabs = tabs
            for viewer in self._viewers:
                viewer.say(encode(tabs))

    def _on_dialog(self, kind: str, message: str, default_text: str, is_open: bool) -> None:
        valid = _DIALOG_KINDS.get(kind, "alert")
        dialog = DialogShown(
            valid,
            _cut_to(self._hidden(message), MAX_URL),
            _cut_to(self._hidden(default_text), MAX_URL),
            is_open,
        )
        if dialog != self._dialog:
            self._dialog = dialog
            for viewer in self._viewers:
                viewer.say(encode(dialog))

    def _on_file_chooser(self, multiple: bool, is_open: bool) -> None:
        shown = FileChooserShown(multiple, is_open)
        if shown != self._file_chooser:
            self._file_chooser = shown
            for viewer in self._viewers:
                viewer.say(encode(shown))

    def _on_download_begin(self, guid: str, suggested: str) -> None:
        self._pane_downloads.started(guid, suggested)
        self._nudged.set()

    def _on_download_progress(self, guid: str, state: str, received: int, total: int) -> None:
        self._pane_downloads.progressed(guid, state, received, total)
        self._nudged.set()

    def _tell_downloads(self, transfers: object) -> None:
        from cloud_computer.browser_downloads import Transfers

        if not isinstance(transfers, Transfers):
            return
        shown = DownloadsShown(self._pane_downloads.items(transfers))
        if shown != self._downloads:
            self._downloads = shown
            for viewer in self._viewers:
                viewer.say(encode(shown))

    def _tell_page(self, shown: PageShown) -> None:
        page = PageShown(
            _cut_to(self._hidden(shown.url), MAX_URL),
            _cut_to(self._hidden(shown.title), MAX_URL),
            shown.back,
            shown.forward,
        )
        if page != self._page:
            self._page = page
            for viewer in self._viewers:
                viewer.say(encode(page))

    def _tell(self, status: Status) -> None:
        if status != self._status:
            self._status = status
            for viewer in self._viewers:
                viewer.say(encode(status))

    def _framed(self, jpeg: bytes, page: tuple[float, float]) -> None:
        gen = self._lens.stream_gen if self._lens is not None else 0
        frame_key = (gen, page, hashlib.blake2b(jpeg, digest_size=16).digest())
        if frame_key == self._last_frame_key:
            return
        self._last_frame_key = frame_key
        self._seq += 1
        seq = self._seq
        self._shapes[seq] = page
        while len(self._shapes) > _SHAPES_KEPT:
            self._shapes.popitem(last=False)
        self._last, self._last_crisp = encode(PageFrame(seq, jpeg)), None
        for viewer in self._viewers:
            viewer.show(self._last)
        if not self._capturing_crisp:
            self._cancel_settle()
            self._settle_task = asyncio.create_task(self._capture_settled(seq))

    async def _capture_settled(self, expected_seq: int) -> None:
        expected_view = self._view
        try:
            await asyncio.sleep(_SETTLE_DELAY)
        except asyncio.CancelledError:
            return
        lens = self._lens
        ready = self._seq == expected_seq and self._view == expected_view and self._viewers
        if not ready or lens is None or lens.dialog_open:
            return
        expected_stream = (getattr(lens, "tab", None), getattr(lens, "stream_gen", 0))
        self._capturing_crisp = True
        try:
            png = await lens.capture_crisp()
        finally:
            self._capturing_crisp = False
        switched = (getattr(lens, "tab", None), getattr(lens, "stream_gen", 0)) != expected_stream
        if (switched or self._seq != expected_seq) and self._viewers and self._lens is lens:
            self._settle_task = asyncio.create_task(self._capture_settled(self._seq))
        stale = switched or self._view != expected_view or self._lens is not lens
        if stale or png is None or len(png) > MAX_PNG or not self._viewers:
            return
        digest = hashlib.blake2b(png, digest_size=16).digest()
        if digest == self._last_crisp_digest and self._last_crisp is not None:
            return
        try:
            encoded = encode(CrispFrame(self._seq, png))
        except FrameRefused:
            return
        self._last_crisp, self._last_crisp_digest = encoded, digest
        for viewer in self._viewers:
            viewer.show(encoded)

    def _tell_cursor(self, name: str) -> None:
        cursor = cast(CursorName, name if name in _VALID_CURSORS else "default")
        if cursor != self._cursor:
            self._cursor = cursor
            encoded = encode(CursorShown(cursor))
            for viewer in self._viewers:
                viewer.say(encoded)

    def _opened(self, target_id: str, opener_id: str | None) -> None:
        if (
            self._lens is not None
            and self._browsers.control(self._task_id).holder == "rep"
            and (opener_id is None or opener_id == self._lens.tab)
        ):
            self._user_tab = target_id
            self._nudged.set()

    def _closed(self, target_id: str, opener_id: str | None) -> None:
        if target_id == self._user_tab:
            pages = self._lens.pages if self._lens else {}
            self._user_tab = opener_id if opener_id in pages else None
            self._nudged.set()

    async def _work(self) -> None:
        while True:
            await self._has_input.wait()
            self._has_input.clear()
            while self._input:
                said, viewer = self._input.popleft()
                if isinstance(said, Pointer) and self._lens is not None:
                    await self._lens.picture_taken()
                if (
                    not isinstance(said, DownloadRequest)
                    and not self._browsers.control(self._task_id).may_input
                ):
                    continue
                try:
                    await self._do(said, viewer)
                except Exception:  # noqa: BLE001 - one lost press never stops the next
                    _LOG.debug("The Screen's input didn't reach the page", exc_info=True)

    async def _do(self, said: Input, viewer: _Viewer) -> None:
        lens = self._lens
        if lens is None:
            return
        match said:
            case Pointer():
                width, height = self._shapes.get(said.seq) or next(
                    reversed(self._shapes.values()), (0.0, 0.0)
                )
                px, py = said.x * width, said.y * height
                mods = pointer_modifiers(said.modifiers, viewer=viewer.keys, chrome=self._keys)
                await lens.point(said, px, py, modifiers=mods)
                if said.action == "down" and said.button != "none":
                    self._held_buttons[said.button] = (px, py)
                elif said.action == "up" and said.button != "none":
                    self._held_buttons.pop(said.button, None)
                elif said.action == "move":
                    now = asyncio.get_running_loop().time()
                    if now - self._cursor_at_time >= _CURSOR_INTERVAL:
                        self._cursor_at_time = now
                        self._tell_cursor(await lens.cursor_at(px, py))
            case Key():
                await lens.press(chrome_key(said, viewer=viewer.keys, chrome=self._keys))
                if said.action == "down":
                    self._held_keys[said.code or said.key] = (said, viewer.keys)
                else:
                    self._held_keys.pop(said.code or said.key, None)
            case Text():
                await lens.insert(said.text)
            case Copy():
                text = self._hidden(await lens.selection(cut=said.cut))
                viewer.say(encode(Copied(_cut_to(text, MAX_TEXT))))
            case Nav(action="go", url=url):
                if openable(url) and await self._carried(url):
                    await lens.go(url)
                else:
                    viewer.say(encode(GoRefused(url)))
            case Nav(action=action):
                await lens.move(action)
            case TabAction():
                if said.action == "switch" and said.tab_id in lens.pages:
                    self._user_tab = said.tab_id
                    self._nudged.set()
                elif said.action == "new":
                    target_url = (
                        said.url
                        if (said.url and openable(said.url) and await self._carried(said.url))
                        else ""
                    )
                    if created := await lens.new_tab(target_url):
                        self._user_tab = created
                        self._nudged.set()
                elif said.action == "close":
                    await lens.close_tab(said.tab_id)
                    self._nudged.set()
            case DialogAnswer(accept=accept, text=text):
                await lens.answer_dialog(accept=accept, text=text)
            case FindInPage(query=query, forward=forward):
                await lens.find(query, forward=forward)
            case ZoomPage(level=level):
                await lens.set_zoom(level)
            case FileUpload(name=name, data=data):
                staged = await asyncio.to_thread(self._uploads.stage, name, data)
                await lens.attach_files([staged])
            case DownloadRequest(id=download_id):
                browser = self._browsers.browser_of(self._task_id)
                if browser is None:
                    return
                found = await asyncio.to_thread(
                    self._pane_downloads.read, browser.transfers, download_id
                )
                if found is not None:
                    filename, payload = found
                    viewer.say(encode(DownloadData(download_id, filename, payload)))
            case MediaAction(action=action):
                self._tell_media(await lens.media_action(action))

    async def _carried(self, url: str) -> bool:
        proxy = self._browsers.proxy
        return proxy is None or await proxy.carries(url)
