"""The Screen on the user's own computer: the page in front of a task's Atlas's Chrome, live, to
every viewer of the task, and the user's input back while they hold it
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).

Per task with at least one viewer, one follower looks every TICK at what the viewers should see
(`Sight`: which Chrome, which tab, which layout) and aims one connection of its own at it (`_Lens`,
beside browser-use's, so pictures never queue in front of Atlas's own calls). So the picture
follows Chrome starting again and Atlas's tabs without the viewer's socket closing for it.

A viewer only watches: it never selects the task's browser, so it never starts a Chrome, never
keeps one from freezing, and never blocks a dead one's restart. While one watches, the task's
Chrome closes after the ordinary idle time instead of as its run ends (`watched`,
docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md).
"""

import asyncio
import base64
import contextlib
import logging
import sys
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from cdp_use import CDPClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser import Browser
from cloud_computer.browsers import Browsers
from cloud_computer.page_screen_frames import (
    MAX_TEXT,
    Copied,
    Copy,
    FrameRefused,
    Key,
    Keys,
    PageFrame,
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
NARROWEST_HELD = 768
"""The narrowest the page is laid out while the user holds it in the pane, in CSS pixels; a
narrower pane shows it scaled down rather than in a phone's layout."""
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

type Input = Pointer | Key | Text | Copy


@dataclass(frozen=True, slots=True)
class Fit:
    """The page's layout while the user holds it in the pane: CSS size and pixel ratio."""

    width: int
    height: int
    scale: float


@dataclass(frozen=True, slots=True)
class Sight:
    """What a task's viewers should see now: `tab` None shows nothing new."""

    tab: str | None
    fit: Fit | None
    focused: bool
    picture: tuple[int, int]


def held_fit(view: View) -> Fit:
    """The pane's CSS size, widened to NARROWEST_HELD keeping its shape, at its pixel ratio up to
    SHARPEST."""
    scale = min(view.scale, SHARPEST)
    if view.width >= NARROWEST_HELD:
        return Fit(view.width, view.height, scale)
    return Fit(NARROWEST_HELD, max(1, int(view.height * NARROWEST_HELD / view.width)), scale)


def picture_box(view: View | None) -> tuple[int, int]:
    """The largest picture the pane can show, in device pixels: Chrome fits the page's shape in
    it, so no pixel is sent that the pane can't show."""
    if view is None:
        return 1280, 800
    scale = min(view.scale, SHARPEST)
    return max(1, round(view.width * scale)), max(1, round(view.height * scale))


class PageScreens:
    """Every task's page Screen on this computer."""

    def __init__(
        self,
        browsers: Browsers,
        *,
        hidden: Callable[[str], str],
        platform: str = sys.platform,
        tick: float = TICK,
    ) -> None:
        """`hidden`: text with each value a private fill typed taken out, applied to copied
        text before it leaves the service."""
        self._browsers = browsers
        self._hidden = hidden
        self._keys: Keys = "mac" if platform == "darwin" else "pc"
        self._tick = tick
        self._screens: dict[str | None, _PageScreen] = {}
        self._stopping: dict[str | None, asyncio.Task[None]] = {}

    def watched(self, task_id: str | None) -> bool:
        """Whether at least one viewer watches the task's page now."""
        return task_id in self._screens

    async def serve(
        self, task_id: str | None, viewer: WebSocket, *, on_input: Callable[[], None]
    ) -> None:
        """Stream the task's page to the accepted `viewer` until it leaves; a message it can't
        have sent closes it CLOSES_UNREADABLE. Input reaches the page only while the user holds
        the task."""
        screen = self._screens.get(task_id)
        if screen is None:
            if stopping := self._stopping.get(task_id):
                await asyncio.shield(stopping)
            screen = self._screens.get(task_id) or _PageScreen(
                task_id, self._browsers, self._hidden, self._keys, self._tick
            )
            self._screens[task_id] = screen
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
                # Its own task, so the last viewer's socket closes without waiting on Chrome.
                stopping = self._stopping[task_id] = asyncio.create_task(screen.stop())
                stopping.add_done_callback(lambda _: self._stopped(task_id, stopping))

    def _stopped(self, task_id: str | None, stopping: asyncio.Task[None]) -> None:
        if self._stopping.get(task_id) is stopping:
            del self._stopping[task_id]
        if not stopping.cancelled() and (failed := stopping.exception()):
            _LOG.debug("The Screen's follower didn't stop cleanly", exc_info=failed)

    async def handed_back(self, task_id: str | None) -> None:
        """The user handed the task back: the page leaves the pane's layout, and Atlas works on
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
        """Latest wins: a viewer that falls behind skips pictures, never queues them."""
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
    """One task's follower, its viewers and its user's input."""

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
        self._last: bytes | None = None
        self._seq = 0
        self._shapes: OrderedDict[int, tuple[float, float]] = OrderedDict()
        self._input: deque[tuple[Input, _Viewer]] = deque()
        self._has_input = asyncio.Event()
        self._nudged = asyncio.Event()
        self._aiming = asyncio.Lock()
        self._tasks = [asyncio.create_task(self._follow()), asyncio.create_task(self._work())]

    def join(self, viewer: _Viewer) -> None:
        self._viewers.add(viewer)
        if self._status is not None:
            viewer.say(encode(self._status))
        if self._last is not None:
            viewer.show(self._last)
        self._nudged.set()

    def leave(self, viewer: _Viewer) -> bool:
        """Whether that was the last viewer."""
        self._viewers.discard(viewer)
        return not self._viewers

    def viewed(self, view: View) -> None:
        self._view = view
        self._nudged.set()

    def put(self, said: Input, viewer: _Viewer) -> None:
        """In order, with a run of pointer moves kept to the latest, so a slow page never builds a
        backlog of moves but loses no press, key or text."""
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
                await finish_cleanup(self._lens.close())
                self._lens = None

    async def handed_back(self) -> None:
        async with self._aiming:
            lens, tab, self._user_tab = self._lens, self._user_tab, None
            if lens is None:
                return
            tab = tab or lens.tab
            with contextlib.suppress(Exception):
                await lens.aim(Sight(lens.tab, None, False, picture_box(self._view)))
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

    async def _look(self) -> None:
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
        window = self._browsers.shown(self._task_id)
        await self._lens.aim(
            Sight(
                tab=self._user_tab if held else chrome.screen.front_tab,
                fit=held_fit(self._view) if held and self._view and not window else None,
                focused=held,
                picture=picture_box(self._view),
            ),
            layout=chrome.screen.layout,
        )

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


def _cut_to(text: str, units: int) -> str:
    if len(text.encode("utf-16-le", "surrogatepass")) <= 2 * units:
        return text
    return text.encode("utf-16-le", "surrogatepass")[: 2 * units].decode("utf-16-le", "ignore")


class _Lens:
    """One connection to one Chrome: the screencast of one tab, the user's input into it, and the
    pane's layout while the user holds it."""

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
        """Every page target (no frames, no workers), and the page it was opened from."""
        self.tab: str | None = None
        self._client = client
        self._on_frame, self._on_opened, self._on_closed = on_frame, on_opened, on_closed
        self._session: str | None = None
        self._sight: Sight | None = None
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
            await client.send.Target.setDiscoverTargets(params={"discover": True})
        except BaseException:
            await finish_cleanup(client.stop())
            raise
        return lens

    @property
    def lost(self) -> bool:
        reading = self._client._message_handler_task  # pyright: ignore[reportPrivateUsage] - cdp_use's client shows no other way to see its connection end
        return reading is None or reading.done()

    async def aim(self, sight: Sight, *, layout: tuple[int, int, float] | None = None) -> None:
        """Make the lens match `sight`, changing only what differs, so running it twice ends as
        running it once. `layout`: Atlas's own, put back when the pane's fit comes off."""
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
            if before is None or sight.fit != before.fit:
                fitted = before is not None and before.fit is not None
                await self._fit(sight.fit, self._session, fitted=fitted)
            if before is None or sight.focused != before.focused:
                await self._on_page(
                    "Emulation.setFocusEmulationEnabled", {"enabled": sight.focused}
                )
            if before is None or sight.picture != before.picture:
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

    async def _fit(self, fit: Fit | None, session: str | None, *, fitted: bool) -> None:
        """The pane's layout, or with None Atlas's own back once the pane's was `fitted`."""
        # Chrome keeps one layout per page whichever connection set it, clearing it clears
        # browser-use's too, and a connection setting the values it set before changes nothing:
        # so clear first, then set what should hold, Atlas's own included.
        if fit is None and not fitted:
            return
        await self._send("Emulation.clearDeviceMetricsOverride", {}, session)
        size = (fit.width, fit.height, fit.scale) if fit else self._layout
        if size is not None:
            width, height, scale = size
            await self._send(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False},
                session,
            )

    async def _let_go(self) -> None:
        session, sight = self._session, self._sight
        self.tab, self._session = None, None
        if session is None:
            return
        with contextlib.suppress(Exception):
            if sight is not None:
                await self._send("Page.stopScreencast", {}, session)
                if sight.fit is not None:
                    await self._fit(None, session, fitted=True)
                if sight.focused:
                    await self._send(
                        "Emulation.setFocusEmulationEnabled", {"enabled": False}, session
                    )
            await self._send("Target.detachFromTarget", {"sessionId": session})
        self._sight = None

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

    async def insert(self, text: str) -> None:
        await self._on_page("Input.insertText", {"text": text})

    async def selection(self, *, cut: bool) -> str:
        """The selection of the streamed tab's focused frame: a field's selected value (never a
        password field's), else the document's. A frame of another site reads as nothing."""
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
            self._on_opened(info["targetId"], info.get("openerId"))

    def _changed(self, event: Any, _: str | None) -> None:
        info = event["targetInfo"]
        if info["type"] == "page" and info["targetId"] not in self.pages:
            self._created(event, _)

    def _destroyed(self, event: Any, _: str | None) -> None:
        target_id = event["targetId"]
        if target_id in self.pages:
            opener = self.pages.pop(target_id)
            if target_id == self.tab:
                self.tab, self._session, self._sight = None, None, None
            self._on_closed(target_id, opener)

    def _detached(self, event: Any, _: str | None) -> None:
        if event.get("sessionId") == self._session:
            self.tab, self._session, self._sight = None, None, None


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
