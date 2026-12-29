"""The Screen's own CDP connection to Atlas's Chrome: aims at one tab, sets its layout, streams
screencast frames, reads its navigation history, and delivers user input and clipboard reads."""

import asyncio
import base64
import contextlib
import io
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from cdp_use import CDPClient
from PIL import Image
from websockets.exceptions import WebSocketException

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser import Browser
from cloud_computer.page_screen_frames import MediaOp, MediaShown, PageShown, Pointer, View
from cloud_computer.page_screen_keys import ChromeKey
from cloud_computer.page_screen_media import MEDIA_STATE_JS, media_action_js, parse_media

JPEG_QUALITY = 72
NARROWEST = 768
TALLEST_RATIO = 1.15
SHARPEST = 1.5
MAX_PICTURE = 2560
_ANSWER_SECONDS = 10.0
_BUTTONS = {"left": 1, "right": 2, "middle": 4, "none": 0}
_MOUSE = {
    "down": "mousePressed",
    "up": "mouseReleased",
    "move": "mouseMoved",
    "wheel": "mouseWheel",
}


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
    height = max(1, int(view.height * NARROWEST / view.width))
    return Fit(NARROWEST, min(height, round(NARROWEST * TALLEST_RATIO)), scale)


def picture_box(view: View | None, fit: Fit | None = None) -> tuple[int, int]:
    if view is None:
        return 1280, 800
    scale = min(view.scale, SHARPEST)
    width = max(1, round(view.width * scale))
    height = max(1, round(view.height * scale))
    if fit is not None:
        width = max(width, round(fit.width * fit.scale))
        height = max(height, round(fit.height * fit.scale))
    return min(MAX_PICTURE, width), min(MAX_PICTURE, height)


class PageLens:
    def __init__(
        self,
        chrome: Browser,
        client: CDPClient,
        on_frame: Callable[[bytes, tuple[float, float]], None],
        on_opened: Callable[[str, str | None], None],
        on_closed: Callable[[str, str | None], None],
        on_detached: Callable[[], None] | None = None,
        on_dialog: Callable[[str, str, str, bool], None] | None = None,
        on_file_chooser: Callable[[bool, bool], None] | None = None,
        on_download_begin: Callable[[str, str], None] | None = None,
        on_download_progress: Callable[[str, str, int, int], None] | None = None,
        pane_download_dir: Callable[[], str] | None = None,
    ) -> None:
        self.chrome = chrome
        self.pages: dict[str, str | None] = {}
        self.addresses: dict[str, PageShown] = {}
        self.tab: str | None = None
        self.dialog_open = False
        self.chooser_node_id: int | None = None
        self._client = client
        self._on_frame, self._on_opened, self._on_closed = on_frame, on_opened, on_closed
        self._on_detached = on_detached
        self._on_dialog = on_dialog
        self._on_file_chooser = on_file_chooser
        self._on_download_begin = on_download_begin
        self._on_download_progress = on_download_progress
        self._pane_download_dir = pane_download_dir
        self._session: str | None = None
        self._sight: Sight | None = None
        self._applied_fit: Fit | None = None
        self._needs_layout_restore = False
        # Held while Chrome takes a picture: a page with a pixel ratio of its own is scaled by it
        # until the picture is done, and is then laid out as it was before.
        self._picturing = asyncio.Lock()
        self._picture: asyncio.Timeout | None = None
        self._layout: tuple[int, int, float] | None = None
        self._acks: set[asyncio.Task[Any]] = set()
        self._ack_failed = False
        self.stream_gen = 0

    @classmethod
    async def open(
        cls,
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
    ) -> "PageLens":
        client = CDPClient(chrome.screen.devtools_socket)
        await client.start()
        lens = cls(
            chrome,
            client,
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
        try:
            client.register.Page.screencastFrame(lens._framed)
            client.register.Page.javascriptDialogOpening(lens._dialog_opening)
            client.register.Page.javascriptDialogClosed(lens._dialog_closed)
            client.register.Page.fileChooserOpened(lens._file_chooser_opened)
            client.register.Browser.downloadWillBegin(lens._download_begin)
            client.register.Browser.downloadProgress(lens._download_progress)
            with contextlib.suppress(Exception):
                await client.send.Browser.setDownloadBehavior(
                    params={
                        "behavior": "allowAndName",
                        "downloadPath": str(chrome.transfers.downloads),
                        "eventsEnabled": True,
                    }
                )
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
        return self._applied_fit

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
        except (RuntimeError, ConnectionError, TimeoutError, OSError, WebSocketException):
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
            self._picturing = asyncio.Lock()
            self.dialog_open = False
            with contextlib.suppress(Exception):
                await self._send("Page.enable", {}, self._session)
        before = self._sight
        needs_restart = (
            before is None
            or sight.picture != before.picture
            or sight.fit != before.fit
            or self._ack_failed
        )
        try:
            # Stop the running screencast before clearing/setting device metrics so Chrome doesn't
            # emit a transient frame at its cleared default viewport during a pane resize.
            if needs_restart and before is not None:
                await self._on_page("Page.stopScreencast", {})
            if sight.fit != self._applied_fit:
                async with self._picturing:
                    await self._fit(sight.fit, self._session)
            if before is None or sight.focused != before.focused:
                await self._on_page(
                    "Emulation.setFocusEmulationEnabled", {"enabled": sight.focused}
                )
                with contextlib.suppress(Exception):
                    await self._on_page(
                        "Page.setInterceptFileChooserDialog", {"enabled": sight.focused}
                    )
                with contextlib.suppress(Exception):
                    if sight.focused and self._pane_download_dir is not None:
                        await self._client.send.Browser.setDownloadBehavior(
                            params={
                                "behavior": "allowAndName",
                                "downloadPath": self._pane_download_dir(),
                                "eventsEnabled": True,
                            }
                        )
                    else:
                        await self.chrome.transfers.reassert()
                if not sight.focused and self.chooser_node_id is not None:
                    self.chooser_node_id = None
                    if self._on_file_chooser is not None:
                        self._on_file_chooser(False, False)
            # A running screencast may send nothing for an unchanging page's new layout.
            if needs_restart:
                self._ack_failed = False
                self.stream_gen += 1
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
        self._needs_layout_restore = True
        await self._send("Emulation.clearDeviceMetricsOverride", {}, session)
        self._applied_fit = None
        size = (fit.width, fit.height, fit.scale) if fit else self._layout
        if size is not None:
            width, height, scale = size
            await self._send(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False},
                session,
            )
        self._applied_fit = fit
        if fit is None:
            self._needs_layout_restore = False

    async def _let_go(self) -> None:
        session, sight, tab, needs_restore = (
            self._session,
            self._sight,
            self.tab,
            self._needs_layout_restore,
        )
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
                    await self._send(
                        "Page.setInterceptFileChooserDialog", {"enabled": False}, session
                    )
                    await self.chrome.transfers.reassert()
            await self._send("Target.detachFromTarget", {"sessionId": session})
        self.chooser_node_id = None
        self._sight, self._applied_fit, self._needs_layout_restore = None, None, False
        if needs_restore and tab is not None:
            with contextlib.suppress(Exception):
                await self.chrome.screen.lay_out_again(tab)

    async def attach_files(self, paths: list[str]) -> bool:
        """Attach staged local file paths to the active file chooser or nearest file input."""
        if self._session is None or not paths:
            return False
        node_id = self.chooser_node_id
        self.chooser_node_id = None
        if self._on_file_chooser is not None:
            self._on_file_chooser(False, False)
        if node_id is None:
            node_id = await self._find_file_input()
        if node_id is None:
            return False
        with contextlib.suppress(Exception):
            await self._on_page("DOM.enable", {})
        await self._on_page("DOM.setFileInputFiles", {"files": paths, "backendNodeId": node_id})
        return True

    async def _find_file_input(self) -> int | None:
        expr = """(() => {
            const active = document.activeElement;
            if (active && active.tagName === "INPUT" && active.type === "file") return active;
            const walk = (root) => {
                const direct = root.querySelector('input[type="file"]');
                if (direct) return direct;
                for (const el of root.querySelectorAll("*")) {
                    if (el.shadowRoot) {
                        const found = walk(el.shadowRoot);
                        if (found) return found;
                    }
                }
                return null;
            };
            return walk(document);
        })()"""
        try:
            answer = await self._on_page("Runtime.evaluate", {"expression": expr})
            object_id = answer.get("result", {}).get("objectId")
            if not isinstance(object_id, str):
                return None
            described = await self._on_page("DOM.describeNode", {"objectId": object_id})
            node = described.get("node")
            if isinstance(node, dict):
                backend_id = cast(dict[str, Any], node).get("backendNodeId")
                return backend_id if isinstance(backend_id, int) else None
        except Exception:  # noqa: BLE001 - best-effort drop target lookup
            return None
        return None

    async def answer_dialog(self, *, accept: bool, text: str = "") -> None:
        if not self.dialog_open or self._session is None:
            return
        params: dict[str, Any] = {"accept": accept}
        if text:
            params["promptText"] = text
        with contextlib.suppress(Exception):
            await self._on_page("Page.handleJavaScriptDialog", params)
        self.dialog_open = False

    async def dismiss_dialog(self) -> None:
        await self.answer_dialog(accept=False)

    async def new_tab(self, url: str = "about:blank") -> str | None:
        answer = await self._send("Target.createTarget", {"url": url or "about:blank"})
        target_id = answer.get("targetId")
        return str(target_id) if isinstance(target_id, str) else None

    async def close_tab(self, target_id: str) -> None:
        if target_id in self.pages and len(self.pages) > 1:
            await self._send("Target.closeTarget", {"targetId": target_id})

    async def find(self, query: str, *, forward: bool = True) -> None:
        if not query:
            with contextlib.suppress(Exception):
                await self._on_page(
                    "Runtime.evaluate",
                    {
                        "expression": "window.getSelection()?.removeAllRanges()",
                        "returnByValue": True,
                    },
                )
            return
        backwards = "false" if forward else "true"
        expr = f"window.find({json.dumps(query)}, false, {backwards}, true, false, false, false)"
        with contextlib.suppress(Exception):
            await self._on_page("Runtime.evaluate", {"expression": expr, "returnByValue": True})

    async def set_zoom(self, level: float) -> None:
        clamped = max(0.5, min(2.0, level))
        expr = f"document.documentElement.style.zoom = {'' if clamped == 1.0 else str(clamped)!r}"
        with contextlib.suppress(Exception):
            await self._on_page("Runtime.evaluate", {"expression": expr, "returnByValue": True})

    async def capture_crisp(self) -> bytes | None:
        """Capture one lossless PNG of the settled active tab, or None if unavailable."""
        if self._session is None or self.dialog_open:
            return None
        try:
            async with self._picturing, asyncio.timeout(None) as self._picture:
                try:
                    answer = await self._on_page(
                        "Page.captureScreenshot", {"format": "png", "fromSurface": True}
                    )
                finally:
                    self._picture = None
            encoded = answer.get("data")
            if not isinstance(encoded, str) or not encoded:
                return None
            return await asyncio.to_thread(_optimize_crisp_png, base64.b64decode(encoded))
        except Exception:  # noqa: BLE001 - crisp refresh is best-effort; JPEG stream continues
            return None

    async def picture_taken(self) -> None:
        """Wait until the page is no longer scaled for a picture."""
        async with self._picturing:
            pass

    async def cursor_at(self, x: float, y: float) -> str:
        """Resolve the effective CSS cursor keyword at CSS viewport point `(x, y)`."""
        if self._session is None or self.dialog_open:
            return "default"
        expr = f"""(() => {{
            let el = document.elementFromPoint({x!r}, {y!r});
            while (el && el.shadowRoot) {{
                const inner = el.shadowRoot.elementFromPoint({x!r}, {y!r});
                if (!inner || inner === el) break;
                el = inner;
            }}
            if (!el) return "default";
            const raw = getComputedStyle(el).cursor || "auto";
            const token = raw.split(",").pop().trim().toLowerCase();
            if (token && token !== "auto") return token;
            if (el.isContentEditable) return "text";
            const tag = el.tagName;
            if (tag === "TEXTAREA") return "text";
            if (tag === "INPUT") {{
                const t = (el.type || "text").toLowerCase();
                const nonText = [
                    "button", "submit", "reset", "checkbox", "radio", "range", "color", "file",
                ];
                return nonText.includes(t) ? "pointer" : "text";
            }}
            if (el.closest("a[href], button, [role='button'], summary, label, select"))
                return "pointer";
            return "default";
        }})()"""
        try:
            answer = await self._on_page(
                "Runtime.evaluate", {"expression": expr, "returnByValue": True}
            )
            value = answer.get("result", {}).get("value")
            return value if isinstance(value, str) else "default"
        except Exception:  # noqa: BLE001 - cursor hint is best-effort
            return "default"

    async def point(
        self, pointer: Pointer, x: float, y: float, *, modifiers: int | None = None
    ) -> None:
        pressed = _BUTTONS[pointer.button] if pointer.action in ("down", "move") else 0
        await self.picture_taken()
        await self._on_page(
            "Input.dispatchMouseEvent",
            {
                "type": _MOUSE[pointer.action],
                "x": x,
                "y": y,
                "modifiers": pointer.modifiers if modifiers is None else modifiers,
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

    async def media_state(self) -> MediaShown:
        """Inspect `<video>`/`<audio>` playback and mute state in the active tab."""
        if self._session is None or self.dialog_open:
            return MediaShown(False, False, False)
        try:
            answer = await self._on_page(
                "Runtime.evaluate", {"expression": MEDIA_STATE_JS, "returnByValue": True}
            )
            return parse_media(answer.get("result", {}).get("value"))
        except Exception:  # noqa: BLE001 - page may detach mid-evaluate
            return MediaShown(False, False, False)

    async def media_action(self, action: MediaOp) -> MediaShown:
        """Toggle mute or playback on media elements in the active tab."""
        if self._session is None or self.dialog_open:
            return MediaShown(False, False, False)
        try:
            answer = await self._on_page(
                "Runtime.evaluate",
                {"expression": media_action_js(action), "returnByValue": True},
            )
            return parse_media(answer.get("result", {}).get("value"))
        except Exception:  # noqa: BLE001 - page may detach mid-evaluate
            return MediaShown(False, False, False)

    async def insert(self, text: str) -> None:
        # Fire a DOM paste event so rich editors (Notion, ProseMirror, OTP fields) hear it,
        # falling back to Input.insertText when the page did not handle the paste event itself.
        answer = await self._on_page(
            "Runtime.evaluate",
            {
                "expression": _PASTE.replace("TEXT_JSON", json.dumps(text)),
                "returnByValue": True,
                "userGesture": True,
            },
        )
        if answer.get("result", {}).get("value") is True:
            return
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
        width, height = float(metadata["deviceWidth"]), float(metadata["deviceHeight"])
        if (fit := self._applied_fit) is not None and fit.scale != 1:
            scaled_for_a_picture = abs(width - fit.width * fit.scale) <= 1
            if scaled_for_a_picture:
                return
        self._on_frame(base64.b64decode(event["data"]), (width, height))

    def _acked(self, ack: asyncio.Task[Any]) -> None:
        self._acks.discard(ack)
        if not ack.cancelled() and ack.exception() is not None:
            self._ack_failed = True
            if self._on_detached is not None:
                self._on_detached()

    def _dialog_opening(self, event: Any, session_id: str | None) -> None:
        if session_id is None or session_id != self._session:
            return
        self.dialog_open = True
        if self._picture is not None:
            # Chrome finishes the picture only after the user answers.
            self._picture.reschedule(0)
            self._picture = None
        if self._on_dialog is not None:
            self._on_dialog(
                str(event.get("type", "alert")),
                str(event.get("message", "")),
                str(event.get("defaultPrompt", "")),
                True,
            )

    def _dialog_closed(self, _event: Any, session_id: str | None) -> None:
        if session_id is None or session_id != self._session:
            return
        self.dialog_open = False
        if self._on_dialog is not None:
            self._on_dialog("alert", "", "", False)

    def _file_chooser_opened(self, event: Any, session_id: str | None) -> None:
        if session_id is None or session_id != self._session:
            return
        backend_id = event.get("backendNodeId")
        if not isinstance(backend_id, int):
            return
        self.chooser_node_id = backend_id
        multiple = event.get("mode") == "selectMultiple"
        if self._on_file_chooser is not None:
            self._on_file_chooser(multiple, True)

    def _download_begin(self, event: Any, _: str | None) -> None:
        if self._on_download_begin is not None:
            self._on_download_begin(
                str(event.get("guid", "")),
                str(event.get("suggestedFilename", "")),
            )

    def _download_progress(self, event: Any, _: str | None) -> None:
        if self._on_download_progress is not None:
            self._on_download_progress(
                str(event.get("guid", "")),
                str(event.get("state", "inProgress")),
                int(event.get("receivedBytes", 0)),
                int(event.get("totalBytes", 0)),
            )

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
                (
                    self.tab,
                    self._session,
                    self._sight,
                    self._applied_fit,
                    self._needs_layout_restore,
                ) = (
                    None,
                    None,
                    None,
                    None,
                    False,
                )
            self._on_closed(target_id, opener)

    def _detached(self, event: Any, _: str | None) -> None:
        if event.get("sessionId") == self._session:
            (
                self.tab,
                self._session,
                self._sight,
                self._applied_fit,
                self._needs_layout_restore,
                self.dialog_open,
            ) = (
                None,
                None,
                None,
                None,
                False,
                False,
            )
            if self._on_detached is not None:
                self._on_detached()


def _optimize_crisp_png(raw: bytes) -> bytes:
    """Drop opaque alpha and re-compress Chrome's fast RGBA PNG when smaller."""
    try:
        with Image.open(io.BytesIO(raw)) as image:
            rgb = image.convert("RGB") if image.mode != "RGB" else image
            out = io.BytesIO()
            rgb.save(out, format="PNG", compress_level=6)
            optimized = out.getvalue()
    except Exception:  # noqa: BLE001 - fall back to Chrome's original PNG if re-encoding fails
        return raw
    return optimized if len(optimized) < len(raw) else raw


_PASTE = """(() => {
  const text = TEXT_JSON;
  let page = document;
  let el = page.activeElement;
  while (el && (el.tagName === "IFRAME" || el.tagName === "FRAME")) {
    try {
      if (!el.contentDocument) break;
      page = el.contentDocument;
      el = page.activeElement;
    } catch (_) { break; }
  }
  while (el && el.shadowRoot && el.shadowRoot.activeElement) {
    el = el.shadowRoot.activeElement;
  }
  if (!el) return false;
  try {
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    const ev = new ClipboardEvent("paste", {
      clipboardData: dt, bubbles: true, cancelable: true,
    });
    return !el.dispatchEvent(ev);
  } catch (_) {
    return false;
  }
})()"""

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
