"""The desktop on a task display: its wallpaper, the dock along its foot, and the private launch
socket the dock's buttons ask. A button never runs an app itself; the service decides
(docs/adr/2026-10-12-the-rep-opens-task-apps-from-a-dock-on-the-cloud-computer.md)."""

import asyncio
import contextlib
import os
import re
import socket
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, cast, get_args

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser import BrowserRefusal
from cloud_computer.files import FileRefusal
from cloud_computer.workload_control import launch_arguments

type DockApp = Literal["chrome", "terminal", "files", "editor", "document", "spreadsheet"]
DOCK_APPS: tuple[str, ...] = get_args(DockApp.__value__)
type Launch = Callable[[DockApp], Awaitable[None]]

# The environment variable naming the launch socket, which the dock passes to its buttons.
LAUNCH_SOCKET = "CLOUD_COMPUTER_LAUNCH_SOCKET"
_LINE = 64


async def serve_launches(path: Path, launch: Launch) -> asyncio.Server:
    """Answer the dock's buttons on `path` (0600: the service's user alone): one app name a line,
    "ok" once `launch` opened it, or "refused: <why>"."""

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            asked = (await asyncio.wait_for(reader.readline(), 5))[:_LINE].decode().strip()
            if asked not in DOCK_APPS:
                reply = "refused: Not a dock app."
            else:
                try:
                    await launch(cast(DockApp, asked))
                    reply = "ok"
                except (BrowserRefusal, FileRefusal, OSError) as error:
                    reply = "refused: " + (str(error) or "The app could not open.")
            writer.write(reply.encode()[:400] + b"\n")
            await writer.drain()
        except (TimeoutError, UnicodeDecodeError, ConnectionError):
            pass
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError):
                await writer.wait_closed()

    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)
    previous = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(answer, path=str(path))
    finally:
        os.umask(previous)
    os.chmod(path, 0o600)
    return server


def ask_launch(path: Path, app: str) -> str:
    """What the service answered a dock button asking for `app`."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(30)
        connection.connect(str(path))
        connection.sendall(app.encode()[:_LINE] + b"\n")
        return connection.makefile().readline().strip()


class Dock:
    """The wallpaper, the tint2 dock and the launch socket on one display, from the provisioned
    desktop folder (`wallpaper.png`, `tint2rc`). Its windows are recorded as it starts, before
    Chrome or any app exists, so a window an app makes can never pass for it."""

    def __init__(self, desktop: Path, folder: Path, environment: dict[str, str]) -> None:
        self._desktop, self._environment = desktop, environment
        self._group = folder.parent.name
        wallpaper = desktop / "wallpaper.png"
        self._wallpaper = wallpaper if wallpaper.is_file() else None
        self.socket = folder / "launch.sock"
        self.windows: frozenset[str] = frozenset()
        self._process: asyncio.subprocess.Process | None = None
        self._server: asyncio.Server | None = None

    async def start(self, launch: Launch) -> None:
        env = {**os.environ, **self._environment}
        if self._wallpaper is not None:
            painter = await asyncio.create_subprocess_exec(
                "/usr/bin/feh", "--no-fehbg", "--bg-fill", str(self._wallpaper), env=env,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
            try:
                await asyncio.wait_for(painter.wait(), 10)
            except TimeoutError:
                painter.kill()
        self._server = await serve_launches(self.socket, launch)
        arguments = launch_arguments(
            ["/usr/bin/tint2", "-c", str(self._desktop / "tint2rc")], self._group
        )
        self._process = await asyncio.create_subprocess_exec(
            *arguments,
            env={**env, LAUNCH_SOCKET: str(self.socket)},
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        # Before Chrome or any app exists, every tint2 window on this display is the dock's. A
        # dock that never shows leaves the display working without one.
        for _ in range(50):
            found = await self._windows(env)
            if found:
                self.windows = frozenset(found)
                return
            await asyncio.sleep(0.1)

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
        if self._process is not None and self._process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self._process.terminate()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._process.wait(), 5)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.socket)

    @staticmethod
    async def _windows(env: dict[str, str]) -> set[str]:
        """The tint2 windows on the display, by id in the form `xprop` lists clients."""
        process = await asyncio.create_subprocess_exec(
            "/usr/bin/xdotool", "search", "--class", "tint2", env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        output, _ = await process.communicate()
        return {hex(int(found)) for found in re.findall(r"\d+", output.decode())}


async def front_chrome(environment: dict[str, str]) -> None:
    """Brings the task's Chrome to the front of its display."""
    await front_window(environment, "chrom")


async def front_window(environment: dict[str, str], window_class: str) -> None:
    """Activate a managed app window, excluding helper windows even with the same class."""

    async def run(*arguments: str) -> str:
        process = await asyncio.create_subprocess_exec(
            *arguments, env={**os.environ, **environment},
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        try:
            output, _ = await process.communicate()
            if process.returncode:
                raise BrowserRefusal("The app isn't open on this display.")
            return output.decode()
        finally:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await finish_cleanup(process.wait())

    try:
        async with asyncio.timeout(10):
            managed = re.findall(
                r"0x[0-9a-f]+", await run("/usr/bin/xprop", "-root", "_NET_CLIENT_LIST")
            )
            matching = {
                hex(int(window))
                for window in (
                    await run("/usr/bin/xdotool", "search", "--class", window_class)
                ).split()
            }
            windows = [window for window in managed if window in matching]
            if not windows:
                raise BrowserRefusal("The app isn't open on this display.")
            await run("/usr/bin/xdotool", "windowactivate", "--sync", windows[-1])
    except TimeoutError:
        raise BrowserRefusal("The app did not come forward. Try its dock icon again.") from None
