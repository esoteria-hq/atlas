"""The engine's own Device on the device line, as `atlas serve` runs it.

See docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md."""

import platform as platforms
import socket
import sqlite3
import sys
from pathlib import Path

from atlas import config, files_computer
from atlas.api.engine_files import EngineFiles
from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices, OnTheLine
from atlas.store import devices as stored


class EngineDevice:
    """Keeps the engine's own Device on `devices`' line, on `platform` (`sys.platform`) with
    `home` the user's home folder (else `local_folders.home`, read at each pass), `name` the
    computer's (else the platform's word for it, as "This PC", else its host name) and `kernel`
    its kernel's release (`platform.release()`), which tells a Windows PC's Linux apart
    (`local_folders.computer_platform`)."""

    def __init__(
        self,
        devices: Devices,
        *,
        platform: str = sys.platform,
        home: Path | None = None,
        name: str | None = None,
        kernel: str | None = None,
    ) -> None:
        self._devices = devices
        self._platform = platform
        self._home = home
        self._name = name
        self._kernel = kernel
        self._files: EngineFiles | None = None
        self._device: OnTheLine | None = None

    def tick(self, now: float) -> None:
        """Attach the Device, or tell what changed of its folders since the last pass."""
        if not local_folders.owns_files_here(self._platform):
            listed = stored.listed(self._devices.database)
            a_mac = not listed or any(device.platform == "macos" for device in listed)
            files_computer.set_computers(
                files_computer.FilesComputers(
                    engine=None,
                    mac=a_mac,
                    commands=a_mac
                    if config.has_cloud_computer()
                    else _a_mac_with(self._devices.database, "mac_commands"),
                    mac_app=a_mac,
                    windows_app=_a_windows_app(self._devices.database),
                    linux_commands=_a_linux_app_with_commands(self._devices.database),
                    linux_app=_a_linux_app(self._devices.database),
                )
            )
            return
        home = self._home or local_folders.home()
        if self._files is None or self._files.home != home:
            self._files = EngineFiles(
                self._platform,
                home,
                name=self._name
                or local_folders.PLATFORMS[self._platform].computer
                or socket.gethostname(),
                account_home=local_folders.account_home(),
            )
            self._device = None
        files = self._files
        opened = files.files_open()
        connectors = ["mac_files"] if opened else []
        device = self._device
        if device is None:
            self._device = self._devices.attach(
                ENGINE_DEVICE_ID,
                name=files.name,
                platform=local_folders.PLATFORMS[self._platform].said,
                connectors=connectors,
                line=files,
                files_open=opened,
            )
        elif (device.connectors, device.files_open) != (frozenset(connectors), opened):
            self._devices.switched(device, connectors, opened)
        database = self._devices.database
        kernel = platforms.release() if self._kernel is None else self._kernel
        files_computer.set_computers(
            files_computer.FilesComputers(
                engine=local_folders.computer_platform(self._platform, kernel),
                mac=_a_mac_with(database, "mac_files"),
                commands=_a_mac_with(database, "mac_commands"),
                mac_app=_a_mac_app(database),
                windows_app=_a_windows_app(database),
                linux_commands=_a_linux_app_with_commands(database),
                linux_app=_a_linux_app(database),
            )
        )


def _a_mac_with(database: sqlite3.Connection, connector: str) -> bool:
    return any(mac.platform == "macos" for mac in stored.with_connector(database, connector))


def _a_mac_app(database: sqlite3.Connection) -> bool:
    return any(
        device.platform == "macos" and device.id != ENGINE_DEVICE_ID
        for device in stored.listed(database)
    )


def _a_linux_app_with_commands(database: sqlite3.Connection) -> bool:
    """Whether a Linux app is remembered with Commands on, awake or asleep: it takes coding jobs.
    The engine's own Device on Linux is no app and runs no command."""
    return any(
        device.platform == "linux" and device.id != ENGINE_DEVICE_ID
        for device in stored.with_connector(database, "mac_commands")
    )


def _a_linux_app(database: sqlite3.Connection) -> bool:
    return any(
        device.platform == "linux" and device.id != ENGINE_DEVICE_ID
        for device in stored.listed(database)
    )


def _a_windows_app(database: sqlite3.Connection) -> bool:
    return any(
        device.platform == "windows" and device.id != ENGINE_DEVICE_ID
        for device in stored.listed(database)
    )
