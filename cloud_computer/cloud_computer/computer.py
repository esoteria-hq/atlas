"""Observation-bound pointer and keyboard control of task-owned native Linux apps."""

import asyncio
import base64
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from cloud_computer.browser import BrowserRefusal, NotAllowed, RepTookOver
from cloud_computer.browser_errors import BrowserSurface
from cloud_computer.contracts import ComputerActionRequest, ComputerObservation
from cloud_computer.display import Display
from cloud_computer.dock import front_window

_APPS = {
    "terminal": "xfce4-terminal",
    "editor": "mousepad",
    "document": "soffice",
    "spreadsheet": "soffice",
    "files": "thunar",
}
_NATIVE = set(_APPS.values())
_KEYS = {
    "Return",
    "Tab",
    "Escape",
    "BackSpace",
    "Delete",
    "Left",
    "Right",
    "Up",
    "Down",
    "Home",
    "End",
    "Page_Up",
    "Page_Down",
    "ctrl+a",
    "ctrl+s",
    "ctrl+z",
    "ctrl+y",
    "ctrl+c",
    "ctrl+v",
    "ctrl+x",
    "ctrl+o",
    "ctrl+n",
    "ctrl+f",
    "ctrl+p",
    "ctrl+shift+s",
    "ctrl+Home",
    "ctrl+End",
    "shift+Tab",
    "alt+F4",
    "F2",
    "F4",
    "F5",
    "F7",
}


@dataclass(frozen=True)
class Observation:
    id: str
    window: str
    epoch: tuple[int, int]
    at: float
    geometry: str


class Computer:
    def __init__(self) -> None:
        self._seen: dict[str, Observation] = {}

    def invalidate(self) -> None:
        self._seen.clear()

    async def ready(self, display: Display, app: str) -> None:
        """Wait for the launched native app to own focus before reporting it open."""
        expected = _APPS[app]
        pattern = "^(soffice|libreoffice.*)$" if expected == "soffice" else f"^{expected}$"
        try:
            async with asyncio.timeout(10):
                while True:
                    try:
                        await front_window(display.environment, pattern)
                        _, window_class = await self._window(display)
                        if window_class.lower() == expected:
                            return
                    except BrowserRefusal:
                        pass
                    await asyncio.sleep(0.1)
        except TimeoutError:
            raise BrowserRefusal("The native app did not open within ten seconds.") from None

    async def observe(
        self, task_id: str, display: Display, epoch: tuple[int, int]
    ) -> ComputerObservation:
        window, window_class = await self._window(display)
        if window_class.lower() in {
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
        }:
            raise BrowserSurface(
                "Chrome uses ReadPageElements, LocatePageTarget and DragPoint. "
                "Do not retry native controls on this page."
            )
        if window_class.lower() not in _NATIVE:
            raise NotAllowed("Select a supported native app before observing its display.")
        await self.check_capture(display, window_class)
        await self.verify_surface(display)
        picture = await _run(
            display,
            ["/usr/bin/import", "-window", "root", "-quality", "78", "jpeg:-"],
            limit=10_000_000,
        )
        await self.check_capture(display, window_class)
        await self.verify_surface(display)
        observation = Observation(
            secrets.token_urlsafe(24),
            window,
            epoch,
            asyncio.get_running_loop().time(),
            await self._geometry(display, window),
        )
        self._seen[task_id] = observation
        return ComputerObservation(
            observation_id=observation.id,
            window_class=window_class,
            width=1920,
            height=1200,
            jpeg_base64=base64.b64encode(picture).decode(),
        )

    async def action(
        self, request: ComputerActionRequest, display: Display, epoch: tuple[int, int]
    ) -> None:
        task_id = request.task_id
        seen = self._seen.pop(task_id or "", None)
        if (
            seen is None
            or seen.id != request.observation_id
            or seen.epoch != epoch
            or asyncio.get_running_loop().time() - seen.at > 30
        ):
            raise RepTookOver(
                "The observation expired or control changed. Observe this task's display again."
            )
        window, window_class = await self._window(display)
        if (
            window != seen.window
            or window_class.lower() not in _NATIVE
            or await self._geometry(display, window) != seen.geometry
        ):
            raise RepTookOver("The focused window changed. Observe this task's display again.")
        await self.check_capture(display, window_class)
        await self.verify_surface(display)
        if request.action in {"click", "double_click", "right_click", "drag"} and (
            request.x is None
            or request.y is None
            or not 0 <= request.x < 1920
            or not 0 <= request.y < 1200
        ):
            raise NotAllowed("Click inside this task's observed display.")
        if request.action in {"click", "double_click", "right_click", "drag"}:
            geometry = dict(
                line.split("=", 1) for line in seen.geometry.splitlines() if "=" in line
            )
            left, top = int(geometry["X"]), int(geometry["Y"])
            width, height = int(geometry["WIDTH"]), int(geometry["HEIGHT"])
            points = [(request.x, request.y)]
            if request.action == "drag":
                points.append((request.to_x, request.to_y))
            if any(
                x is None
                or y is None
                or not left <= x < left + width
                or not top <= y < top + height
                for x, y in points
            ):
                raise NotAllowed(
                    "Act inside the observed app window; desktop launchers are not task tools."
                )
        arguments = self._arguments(request)
        await _run(display, ["/usr/bin/xdotool", *arguments])

    @staticmethod
    def _arguments(request: ComputerActionRequest) -> list[str]:
        if request.action in {"click", "double_click", "right_click"}:
            click = (
                ["click", "--repeat", "2", "--delay", "120", "1"]
                if request.action == "double_click"
                else ["click", "3" if request.action == "right_click" else "1"]
            )
            return ["mousemove", str(request.x), str(request.y), *click]
        if request.action == "drag" and request.to_x is not None and request.to_y is not None:
            return [
                "mousemove",
                str(request.x),
                str(request.y),
                "mousedown",
                "1",
                "mousemove",
                "--sync",
                str(request.to_x),
                str(request.to_y),
                "mouseup",
                "1",
            ]
        if request.action == "type" and request.text is not None:
            return ["type", "--clearmodifiers", "--", request.text]
        if request.action == "key" and request.key in _KEYS:
            return ["key", "--clearmodifiers", request.key]
        if request.action == "scroll" and request.direction:
            return [
                "click",
                "--repeat",
                "3",
                "--delay",
                "80",
                {"up": "4", "down": "5", "left": "6", "right": "7"}[request.direction],
            ]
        raise NotAllowed("Choose valid coordinates, text, a supported key, or a scroll direction.")

    async def check_capture(self, display: Display, window_class: str | None = None) -> None:
        if window_class is None:
            _, window_class = await self._window(display)
        if window_class.lower() not in _NATIVE:
            raise NotAllowed("Select a supported app or use browser DOM tools.")
        if window_class.lower() == _APPS["terminal"]:
            raise NotAllowed(
                "Use the terminal tool; this terminal has no verifiable credential surface."
            )
        await self._audit(display, window_class.lower())

    async def verify_surface(self, display: Display) -> None:
        """Verify every window represented in a root image; credentials never become pixels."""
        windows = (await _run(display, ["/usr/bin/xprop", "-root", "_NET_CLIENT_LIST"])).decode()
        identities = re.findall(r"0x[0-9a-f]+", windows)
        if len(identities) > 32:
            raise RepTookOver("Too many windows to verify. Close extra apps before Hand back.")
        native: set[str] = set()
        for identity in identities:
            if identity in display.dock_windows:
                continue
            text = (await _run(display, ["/usr/bin/xprop", "-id", identity, "WM_CLASS"])).decode()
            names = re.findall(r'"([^"\n]+)"', text)
            name = names[-1].lower() if names else "unknown"
            if name.startswith("libreoffice"):
                name = "soffice"
            if name in {"xterm", _APPS["terminal"]} or name not in _NATIVE | {
                "google-chrome",
                "chromium",
                "google-chrome-stable",
            }:
                raise RepTookOver("An unverifiable window paused capture. Close it or Take over.")
            if name in _NATIVE:
                native.add(name)
        for name in native:
            await self._audit(display, name)

    async def capture(self, display: Display) -> bytes:
        await self.verify_surface(display)
        picture = await _run(
            display,
            ["/usr/bin/import", "-window", "root", "-quality", "78", "jpeg:-"],
            limit=10_000_000,
        )
        await self.verify_surface(display)
        return picture

    async def _audit(self, display: Display, window_class: str) -> None:
        process = await asyncio.create_subprocess_exec(
            "/usr/bin/python3",
            str(Path(__file__).with_name("native_credentials.py")),
            window_class,
            env={**os.environ, **display.environment},
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(process.wait(), 3)
        except TimeoutError:
            process.kill()
            await process.wait()
            raise RepTookOver("App privacy could not be verified. Capture is paused.") from None
        if process.returncode:
            raise RepTookOver(
                "A protected or unverifiable app surface paused capture. Use Take over for login."
            )

    @staticmethod
    async def _geometry(display: Display, window: str) -> str:
        return (
            await _run(display, ["/usr/bin/xdotool", "getwindowgeometry", "--shell", window])
        ).decode()

    @staticmethod
    async def _window(display: Display) -> tuple[str, str]:
        window = (await _run(display, ["/usr/bin/xdotool", "getactivewindow"])).decode().strip()
        property_text = (
            await _run(display, ["/usr/bin/xprop", "-id", window, "WM_CLASS"])
        ).decode()
        names = re.findall(r'"([^"\n]+)"', property_text)
        window_class = names[-1] if names else "unknown"
        if window_class.lower().startswith("libreoffice"):
            window_class = "soffice"
        return window, window_class


async def _run(display: Display, arguments: list[str], *, limit: int = 10000) -> bytes:
    process = await asyncio.create_subprocess_exec(
        *arguments,
        env={**os.environ, **display.environment},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(5):
            assert process.stdout is not None
            output = bytearray()
            while chunk := await process.stdout.read(65536):
                output.extend(chunk)
                if len(output) > limit:
                    raise BrowserRefusal("The display output exceeded its size limit.")
            await process.wait()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise BrowserRefusal(
            "The display operation did not complete. Observe and check the task's app."
        )
    return bytes(output)
