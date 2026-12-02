"""A private Xvnc display and window manager for one task's Chrome and supported apps, with the
provisioned desktop (wallpaper and dock) when there is one."""

import asyncio
import contextlib
import os
import secrets
import struct
from pathlib import Path
from typing import Any

from cloud_computer.browser import BrowserRefusal
from cloud_computer.dock import Dock, Launch
from cloud_computer.workload_control import launch_arguments


class Display:
    def __init__(
        self,
        folder: Path,
        number: int,
        *,
        desktop: Path | None = None,
        launch: Launch | None = None,
    ) -> None:
        self._folder, self._number = folder, number
        self._desktop, self._launch = desktop, launch
        self._dock: Dock | None = None
        self.socket = folder / "screen.sock"
        self.environment = {"DISPLAY": f":{number}", "XAUTHORITY": str(folder / "Xauthority")}
        self._process: asyncio.subprocess.Process | None = None
        self._manager: asyncio.subprocess.Process | None = None
        self._bus: asyncio.subprocess.Process | None = None
        self._accessibility: asyncio.subprocess.Process | None = None

    @property
    def number(self) -> int:
        return self._number

    @property
    def dock_windows(self) -> frozenset[str]:
        """The dock's own windows, recorded as it started; nothing else passes for them."""
        return self._dock.windows if self._dock else frozenset()

    async def start(self) -> None:
        self._folder.mkdir(parents=True, exist_ok=True, mode=0o750)
        os.chmod(self._folder, 0o2750)
        fields = (b"", str(self._number).encode(), b"MIT-MAGIC-COOKIE-1", secrets.token_bytes(16))
        cookie = struct.pack(">H", 65535) + b"".join(
            struct.pack(">H", len(value)) + value for value in fields
        )
        authority = self._folder / "Xauthority"
        descriptor = os.open(
            authority, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o640
        )
        os.fchown(descriptor, -1, self._folder.stat().st_gid)
        with os.fdopen(descriptor, "wb") as file:
            file.write(cookie)
        os.chmod(authority, 0o640)
        await self._start_bus()
        self.socket.unlink(missing_ok=True)
        self._process = await self._spawn(
            "/usr/bin/Xvnc",
            self.environment["DISPLAY"],
            "-auth",
            self.environment["XAUTHORITY"],
            "-noreset",
            "-nolisten",
            "tcp",
            "-rfbport",
            "-1",
            "-rfbunixpath",
            str(self.socket),
            "-rfbunixmode",
            "0600",
            "-SecurityTypes",
            "None",
            "-geometry",
            "1920x1200",
            "-depth",
            "24",
            "-AlwaysShared",
            "-AcceptSetDesktopSize=0",
            "-SendCutText=0",
            "-AcceptCutText=0",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        for _ in range(100):
            if self._process.returncode is not None:
                raise BrowserRefusal("The task display exited before it opened.")
            if self.socket.is_socket():
                await self._start_accessibility()
                self._manager = await self._spawn(
                    "/usr/bin/openbox",
                    *(
                        ["--config-file", str(self._desktop / "openbox.xml")]
                        if self._desktop is not None and (self._desktop / "openbox.xml").is_file()
                        else []
                    ),
                    env={**os.environ, **self.environment},
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                if self._desktop is not None and self._launch is not None:
                    self._dock = Dock(self._desktop, self._folder, self.environment)
                    await self._dock.start(self._launch)
                return
            await asyncio.sleep(0.1)
        raise BrowserRefusal("The task display did not open within ten seconds.")

    async def _start_bus(self) -> None:
        bus = self._folder / "bus.sock"
        bus.unlink(missing_ok=True)
        config = self._folder / "session-bus.conf"
        config.write_text(
            "<busconfig><type>session</type><listen>unix:path="
            + str(bus)
            + '</listen><auth>EXTERNAL</auth><policy context="default">'
            '<allow user="*"/><allow own="*"/><allow send_destination="*"/>'
            '<allow receive_sender="*"/></policy></busconfig>'
        )
        self._bus = await self._spawn(
            "/usr/bin/dbus-daemon",
            "--nofork",
            "--config-file=" + str(config),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        for _ in range(100):
            if self._bus.returncode is not None:
                _, error = await self._bus.communicate()
                raise BrowserRefusal(
                    "The task's accessibility bus exited: " + error.decode(errors="replace")[:1000]
                )
            if bus.is_socket():
                os.chmod(bus, 0o660)
                os.chown(bus, -1, self._folder.stat().st_gid)
                break
            await asyncio.sleep(0.05)
        else:
            raise BrowserRefusal("The task's accessibility bus did not start.")
        self.environment.update(
            {
                "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + str(bus),
                "AT_SPI_BUS_ADDRESS": "unix:path=" + str(bus),
            }
        )

    async def _start_accessibility(self) -> None:
        for _ in range(50):
            probe = await self._spawn(
                "/usr/bin/xdpyinfo",
                "-display",
                self.environment["DISPLAY"],
                env={**os.environ, **self.environment},
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            if await probe.wait() == 0:
                break
            await asyncio.sleep(0.1)
        else:
            raise BrowserRefusal("The task's X display did not become ready.")
        self._accessibility = await self._spawn(
            "/usr/libexec/at-spi2-registryd",
            env={**os.environ, **self.environment},
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )

    async def close(self) -> None:
        if self._dock is not None:
            await self._dock.close()
        for process in (self._manager, self._process, self._accessibility, self._bus):
            if process is None or process.returncode is not None:
                continue
            with contextlib.suppress(ProcessLookupError):
                process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()

    async def _spawn(self, *arguments: str, **options: Any) -> asyncio.subprocess.Process:
        return await asyncio.create_subprocess_exec(
            *launch_arguments(list(arguments), self._folder.parent.name), **options
        )
