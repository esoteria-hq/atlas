"""The Screen on the user's own computer: the page in front of a task's Atlas's Chrome, live, to
every viewer of the task, and the user's input back while they hold it
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).

Per task with at least one viewer, one follower looks every TICK at what the viewers should see
(`Sight`: which Chrome, which tab, which layout) and aims one connection of its own at it (`_Lens`,
beside browser-use's, so pictures never queue in front of Atlas's own calls). So the picture
follows Chrome starting again and Atlas's tabs without the viewer's socket closing for it.

A viewer never selects the task's browser, so it never keeps one from freezing or blocks a dead
one's restart. Arriving while the task's Chrome is closed, it starts it on its last page with
nothing holding it. While one watches, the task's Chrome closes after the ordinary idle time
instead of as its run ends (`watched`,
docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md).
"""

import asyncio
import base64
import contextlib
import logging
import sys
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, cast
from urllib.parse import urlsplit

from cdp_use import CDPClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser import Browser
from cloud_computer.browsers import Browsers
from cloud_computer.page_screen_frames import (
    MAX_TEXT,
    MAX_URL,
    Copied,
    Copy,
    FrameRefused,
    GoRefused,
    Key,
    Keys,
    Nav,
    PageFrame,
    PageShown,
    Pointer,
    Status,
    Text,
    View,
    decode_from_viewer,
    encode,
)
from cloud_computer.page_screen_keys import ChromeKey, chrome_key

_LOG = logging.getLogger(__name__)

TICK = 0.25
JPEG_QUALITY = 75
NARROWEST = 768
SHARPEST = 2.0
CLOSES_UNREADABLE = 4400
_SHAPES_KEPT = 64
_ANSWER_SECONDS = 10.0
_BUTTONS = {"left": 1, "right": 2, "middle": 4, "none": 0}
_MOUSE = {
    "down": "mousePressed",
    "up": "mouseReleased",
    "move": "mouseMoved",
    "wheel": "mouseWheel",
}

type Input = Pointer | Key | Text | Copy | Nav

_RESTORE_WAITS_AT_MOST = 60.0


@dataclass(frozen=True, slots=True)
class Fit:
    width: int
    height: int
    scale: float


@dataclass(frozen=True, slots=True)
class Sight:
    tab: str | None
    fit: Fit | None
    focused: bool
    picture: tuple[int, int]


def pane_fit(view: View, scale: float) -> Fit:
    if view.width >= NARROWEST:
        return Fit(view.width, view.height, scale)
    return Fit(NARROWEST, max(1, int(view.height * NARROWEST / view.width)), scale)


def picture_box(view: View | None) -> tuple[int, int]:
    if view is None:
        return 1280, 800
    scale = min(view.scale, SHARPEST)
    return max(1, round(view.width * scale)), max(1, round(view.height * scale))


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
                message = await viewer.receive()
                if message["type"] == "websocket.disconnect":
                    return
                data = message.get("bytes")
                try:
                    if data is None:
                        raise FrameRefused("the Screen's messages are binary")
                    said = decode_from_viewer(data)
                except FrameRefused:
                    await viewer.close(code=CLOSES_UNREADABLE)
                    return
                if isinstance(said, View):
                    watcher.keys = said.keys
                    screen.viewed(said)
                elif said is not None and self._browsers.control(task_id).may_input:
                    on_input()
                    screen.put(said, watcher)
        except WebSocketDisconnect:
            return
        finally:
            sending.cancel()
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


class _PageScreen:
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
        self._lens: _Lens | None = None
        self._status: Status | None = None
        self._page: PageShown | None = None
        self._opens_chrome = True
        self._last: bytes | None = None
        self._seq = 0
        self._shapes: OrderedDict[int, tuple[float, float]] = OrderedDict()
        self._input: deque[tuple[Input, _Viewer]] = deque()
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
        self._opens_chrome = True
        if self._last is not None:
            viewer.show(self._last)
        self._nudged.set()

    def leave(self, viewer: _Viewer) -> bool:
        self._viewers.discard(viewer)
        return not self._viewers

    def viewed(self, view: View) -> None:
        self._view = view
        self._nudged.set()

    def put(self, said: Input, viewer: _Viewer) -> None:
        if (
            isinstance(said, Pointer)
            and said.action == "move"
            and self._input
            and isinstance(last := self._input[-1][0], Pointer)
            and last.action == "move"
        ):
            self._input[-1] = (said, viewer)
        else:
            self._input.append((said, viewer))
        self._has_input.set()

    async def stop(self) -> None:
        for each in self._tasks:
            each.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        async with self._aiming:
            if self._lens is not None:
                await self._once_between_steps(self._close_lens)

    async def _close_lens(self) -> None:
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

    async def handed_back(self) -> None:
        async with self._aiming:
            lens, tab, self._user_tab = self._lens, self._user_tab, None
            if lens is None:
                return
            tab = tab or lens.tab
            with contextlib.suppress(Exception):
                await lens.aim(
                    Sight(
                        lens.tab,
                        self._fit(held=False, layout=lens.chrome.screen.layout),
                        False,
                        picture_box(self._view),
                    )
                )
            if tab is not None:
                with contextlib.suppress(Exception):
                    await lens.chrome.screen.bring_to_front(tab)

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
            self._lens = await _Lens.open(chrome, self._framed, self._opened, self._closed)
            await self._browsers.viewer_arrived(self._task_id)
        self._tell(Status("live" if self._lens else "closed", self._browsers.shown(self._task_id)))
        if self._lens is None or chrome is None:
            return
        held = self._browsers.control(self._task_id).holder == "rep"
        if held and self._user_tab not in self._lens.pages:
            self._user_tab = chrome.screen.front_tab
        layout = chrome.screen.layout
        lens = self._lens
        sight = Sight(
            tab=self._user_tab if held else chrome.screen.front_tab,
            fit=self._fit(held=held, layout=layout),
            focused=held,
            picture=picture_box(self._view),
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
        self._seq += 1
        self._shapes[self._seq] = page
        while len(self._shapes) > _SHAPES_KEPT:
            self._shapes.popitem(last=False)
        self._last = encode(PageFrame(self._seq, jpeg))
        for viewer in self._viewers:
            viewer.show(self._last)

    def _opened(self, target_id: str, opener_id: str | None) -> None:
        if (
            self._lens is not None
            and opener_id is not None
            and opener_id == self._lens.tab
            and self._browsers.control(self._task_id).holder == "rep"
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
                if not self._browsers.control(self._task_id).may_input:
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
                await lens.point(said, said.x * width, said.y * height)
            case Key():
                await lens.press(chrome_key(said, viewer=viewer.keys, chrome=self._keys))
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

    async def _carried(self, url: str) -> bool:
        proxy = self._browsers.proxy
        return proxy is None or await proxy.carries(url)


def openable(url: str) -> bool:
    """A web address the bar may open: http or https, with a host and no name or password."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and parts.username is None
        and parts.password is None
    )


def _cut_to(text: str, units: int) -> str:
    if len(text.encode("utf-16-le", "surrogatepass")) <= 2 * units:
        return text
    return text.encode("utf-16-le", "surrogatepass")[: 2 * units].decode("utf-16-le", "ignore")


class _Lens:
    def __init__(
        self,
        chrome: Browser,
        client: CDPClient,
        on_frame: Callable[[bytes, tuple[float, float]], None],
        on_opened: Callable[[str, str | None], None],
        on_closed: Callable[[str, str | None], None],
    ) -> None:
        self.chrome = chrome
        self.pages: dict[str, str | None] = {}
        self.addresses: dict[str, PageShown] = {}
        self.tab: str | None = None
        self._client = client
        self._on_frame, self._on_opened, self._on_closed = on_frame, on_opened, on_closed
        self._session: str | None = None
        self._sight: Sight | None = None
        self._fitted: Fit | None = None
        self._override_dirty = False
        self._layout: tuple[int, int, float] | None = None
        self._acks: set[asyncio.Task[Any]] = set()

    @classmethod
    async def open(
        cls,
        chrome: Browser,
        on_frame: Callable[[bytes, tuple[float, float]], None],
        on_opened: Callable[[str, str | None], None],
        on_closed: Callable[[str, str | None], None],
    ) -> "_Lens":
        client = CDPClient(chrome.screen.devtools_socket)
        await client.start()
        lens = cls(chrome, client, on_frame, on_opened, on_closed)
        try:
            client.register.Page.screencastFrame(lens._framed)
            client.register.Target.targetCreated(lens._created)
            client.register.Target.targetInfoChanged(lens._changed)
            client.register.Target.targetDestroyed(lens._destroyed)
            client.register.Target.detachedFromTarget(lens._detached)
            for info in (await client.send.Target.getTargets())["targetInfos"]:
                if info["type"] == "page":
                    lens.pages[info["targetId"]] = info.get("openerId")
                    lens.addresses[info["targetId"]] = PageShown(info["url"], info["title"])
            await client.send.Target.setDiscoverTargets(params={"discover": True})
        except BaseException:
            await finish_cleanup(client.stop())
            raise
        return lens

    @property
    def lost(self) -> bool:
        reading = self._client._message_handler_task  # pyright: ignore[reportPrivateUsage] - cdp_use's client shows no other way to see its connection end
        return reading is None or reading.done()

    @property
    def fit(self) -> Fit | None:
        return self._fitted

    async def shown(self) -> PageShown | None:
        tab, session = self.tab, self._session
        if tab is None or session is None:
            return None
        back, forward = await self._history(session)
        if self.tab != tab or self._session != session:
            return None
        page = self.addresses.get(tab)
        if page is None:
            return None
        return PageShown(page.url, page.title, back, forward)

    async def _history(self, session: str) -> tuple[bool, bool]:
        try:
            answer = await self._send("Page.getNavigationHistory", {}, session)
        except Exception:  # noqa: BLE001 - a tab closing or switching mid-call has no history
            return False, False
        index = answer.get("currentIndex")
        entries = answer.get("entries")
        if isinstance(index, bool) or not isinstance(index, int) or not isinstance(entries, list):
            return False, False
        return index > 0, 0 <= index < len(cast(list[Any], entries)) - 1

    async def aim(self, sight: Sight, *, layout: tuple[int, int, float] | None = None) -> None:
        if layout is not None or self._layout is None:
            self._layout = layout
        if sight.tab != self.tab or self._session is None:
            await self._let_go()
            if sight.tab is None or sight.tab not in self.pages:
                return
            attached = await self._send(
                "Target.attachToTarget", {"targetId": sight.tab, "flatten": True}
            )
            self.tab, self._session, self._sight = sight.tab, attached["sessionId"], None
        before = self._sight
        try:
            if sight.fit != self._fitted:
                await self._fit(sight.fit, self._session)
            if before is None or sight.focused != before.focused:
                await self._on_page(
                    "Emulation.setFocusEmulationEnabled", {"enabled": sight.focused}
                )
            # A running screencast may send nothing for an unchanging page's new layout.
            if before is None or sight.picture != before.picture or sight.fit != before.fit:
                if before is not None:
                    await self._on_page("Page.stopScreencast", {})
                width, height = sight.picture
                await self._on_page(
                    "Page.startScreencast",
                    {
                        "format": "jpeg",
                        "quality": JPEG_QUALITY,
                        "maxWidth": width,
                        "maxHeight": height,
                        "everyNthFrame": 1,
                    },
                )
        except BaseException:
            self._sight = None
            raise
        self._sight = sight

    async def _fit(self, fit: Fit | None, session: str | None) -> None:
        # Chrome shares one layout per page across connections and ignores a repeat: clear first.
        # `_override_dirty` is set from the first send so a cut-short change is undone in
        # `_let_go`, while `_fitted` only holds the fit confirmed applied to Chrome.
        self._override_dirty = True
        await self._send("Emulation.clearDeviceMetricsOverride", {}, session)
        self._fitted = None
        size = (fit.width, fit.height, fit.scale) if fit else self._layout
        if size is not None:
            width, height, scale = size
            await self._send(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False},
                session,
            )
        self._fitted = fit
        if fit is None:
            self._override_dirty = False

    async def _let_go(self) -> None:
        session, sight, tab, dirty = self._session, self._sight, self.tab, self._override_dirty
        self.tab, self._session = None, None
        if session is None:
            return
        with contextlib.suppress(Exception):
            if sight is not None:
                await self._send("Page.stopScreencast", {}, session)
                if sight.focused:
                    await self._send(
                        "Emulation.setFocusEmulationEnabled", {"enabled": False}, session
                    )
            await self._send("Target.detachFromTarget", {"sessionId": session})
        self._sight, self._fitted, self._override_dirty = None, None, False
        if dirty and tab is not None:
            with contextlib.suppress(Exception):
                await self.chrome.screen.lay_out_again(tab)

    async def point(self, pointer: Pointer, x: float, y: float) -> None:
        pressed = _BUTTONS[pointer.button] if pointer.action in ("down", "move") else 0
        await self._on_page(
            "Input.dispatchMouseEvent",
            {
                "type": _MOUSE[pointer.action],
                "x": x,
                "y": y,
                "modifiers": pointer.modifiers,
                "button": pointer.button,
                "buttons": pressed,
                "clickCount": pointer.clicks,
                **(
                    {"deltaX": pointer.dx, "deltaY": pointer.dy}
                    if pointer.action == "wheel"
                    else {}
                ),
            },
        )

    async def press(self, key: ChromeKey) -> None:
        await self._on_page(
            "Input.dispatchKeyEvent",
            {
                "type": key.type,
                "modifiers": key.modifiers,
                "key": key.key,
                "code": key.code,
                "windowsVirtualKeyCode": key.windows_virtual_key_code,
                "autoRepeat": key.auto_repeat,
                "location": key.location,
                "isKeypad": key.is_keypad,
                **({"text": key.text, "unmodifiedText": key.text} if key.text else {}),
                **({"commands": list(key.commands)} if key.commands else {}),
            },
        )

    async def go(self, url: str) -> None:
        await self._on_page("Page.navigate", {"url": url})

    async def move(self, action: str) -> None:
        if action == "reload":
            await self._on_page("Page.reload", {})
            return
        history = await self._on_page("Page.getNavigationHistory", {})
        at = history["currentIndex"] + (-1 if action == "back" else 1)
        if 0 <= at < len(history["entries"]):
            entry = history["entries"][at]["id"]
            await self._on_page("Page.navigateToHistoryEntry", {"entryId": entry})

    async def insert(self, text: str) -> None:
        await self._on_page("Input.insertText", {"text": text})

    async def selection(self, *, cut: bool) -> str:
        answer = await self._on_page(
            "Runtime.evaluate",
            {
                "expression": _SELECTION.replace("CUT", "true" if cut else "false"),
                "returnByValue": True,
                "userGesture": True,
            },
        )
        value = answer.get("result", {}).get("value")
        return value if isinstance(value, str) else ""

    async def close(self) -> None:
        try:
            await self._let_go()
        finally:
            for ack in self._acks:
                ack.cancel()
            await self._client.stop()

    async def _on_page(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._session is None:
            raise RuntimeError("The Screen follows no tab.")
        return await self._send(method, params, self._session)

    async def _send(
        self, method: str, params: dict[str, Any], session: str | None = None
    ) -> dict[str, Any]:
        async with asyncio.timeout(_ANSWER_SECONDS):
            return await self._client.send_raw(method, params, session_id=session)

    def _framed(self, event: Any, session_id: str | None) -> None:
        if session_id is None or session_id != self._session:
            return
        ack = asyncio.create_task(
            self._send("Page.screencastFrameAck", {"sessionId": event["sessionId"]}, session_id)
        )
        self._acks.add(ack)
        ack.add_done_callback(self._acked)
        metadata = event["metadata"]
        self._on_frame(
            base64.b64decode(event["data"]),
            (float(metadata["deviceWidth"]), float(metadata["deviceHeight"])),
        )

    def _acked(self, ack: asyncio.Task[Any]) -> None:
        self._acks.discard(ack)
        if not ack.cancelled():
            ack.exception()

    def _created(self, event: Any, _: str | None) -> None:
        info = event["targetInfo"]
        if info["type"] == "page" and info["targetId"] not in self.pages:
            self.pages[info["targetId"]] = info.get("openerId")
            self.addresses[info["targetId"]] = PageShown(info["url"], info["title"])
            self._on_opened(info["targetId"], info.get("openerId"))

    def _changed(self, event: Any, _: str | None) -> None:
        info = event["targetInfo"]
        if info["type"] != "page":
            return
        if info["targetId"] not in self.pages:
            self._created(event, _)
        self.addresses[info["targetId"]] = PageShown(info["url"], info["title"])

    def _destroyed(self, event: Any, _: str | None) -> None:
        target_id = event["targetId"]
        if target_id in self.pages:
            opener = self.pages.pop(target_id)
            self.addresses.pop(target_id, None)
            if target_id == self.tab:
                self.tab, self._session, self._sight, self._fitted, self._override_dirty = (
                    None,
                    None,
                    None,
                    None,
                    False,
                )
            self._on_closed(target_id, opener)

    def _detached(self, event: Any, _: str | None) -> None:
        if event.get("sessionId") == self._session:
            self.tab, self._session, self._sight, self._fitted, self._override_dirty = (
                None,
                None,
                None,
                None,
                False,
            )


_SELECTION = """(() => {
  const cut = CUT;
  let page = document;
  let element = page.activeElement;
  while (element && (element.tagName === "IFRAME" || element.tagName === "FRAME")) {
    let inner = null;
    try { inner = element.contentDocument; } catch (_) {}
    if (!inner) return "";
    page = inner;
    element = page.activeElement;
  }
  while (element && element.shadowRoot && element.shadowRoot.activeElement) {
    element = element.shadowRoot.activeElement;
  }
  if (element && (element.tagName === "INPUT" || element.tagName === "TEXTAREA")) {
    if (element.type === "password") return "";
    let start = null, end = null;
    try { start = element.selectionStart; end = element.selectionEnd; } catch (_) {}
    if (start === null || start === end) return "";
    const text = element.value.slice(start, end);
    if (cut && !element.readOnly && !element.disabled) page.execCommand("delete");
    return text;
  }
  const selected = page.getSelection();
  const text = selected ? selected.toString() : "";
  if (cut && text && element && element.isContentEditable) page.execCommand("delete");
  return text;
})()"""
