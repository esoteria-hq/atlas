"""The engine's own Device on the device line (`engine_files`), as `atlas serve` runs it: attached
where it owns its computer's files (`local_folders.owns_files_here`: a Self-hosted Atlas off a
Mac), with Files on while a folder of it is open, and told again at each pass when config.yaml
switches a folder or a folder comes or goes, as a Mac's switches are, so the Rolodex's readings
read a folder newly open; and what the model and the user call that computer
(`files_computer`: a computer, or a PC under Windows, and the Mac too while a Mac app has Files
on, even asleep; whether a Mac app has Commands on, which Shell tells of; and whether a Windows
app is remembered, which records Glances as a Mac app does)
(docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md). Where it owns no
files (Esoteria's server, a Mac), only an app answers for them: a Mac's, as before, unless every
computer remembered is another, whose Atlas reads no files and runs no Shell command; a Windows
app there still records Glances."""

import platform as platforms
import socket
import sqlite3
import sys
from pathlib import Path

from atlas import files_computer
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
            # Only an app answers for files and runs commands: a Mac's unless every computer
            # remembered is another (a Windows PC's Commands runs only RunComputerCommand).
            listed = stored.listed(self._devices.database)
            a_mac = not listed or any(device.platform == "macos" for device in listed)
            files_computer.engine_reads_on(
                None,
                beside_a_mac=a_mac,
                mac_commands=a_mac,
                beside_a_windows_app=_a_windows_app(self._devices.database),
                linux_commands=_a_linux_app_with_commands(self._devices.database),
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
        # A Mac app with Files on answers for that Mac's files, in the Mac's words, asleep too: a
        # chat begun while it sleeps keeps the Mac's tools for when it wakes, and is told of both.
        # A Mac app with Commands on runs Shell's commands, which Shell tells of in the Mac's words.
        database = self._devices.database
        kernel = platforms.release() if self._kernel is None else self._kernel
        files_computer.engine_reads_on(
            local_folders.computer_platform(self._platform, kernel),
            beside_a_mac=_a_mac_with(database, "mac_files"),
            mac_commands=_a_mac_with(database, "mac_commands"),
            beside_a_windows_app=_a_windows_app(database),
            linux_commands=_a_linux_app_with_commands(database),
        )


def _a_mac_with(database: sqlite3.Connection, connector: str) -> bool:
    """Whether a Mac app is remembered with `connector` on, awake or asleep."""
    return any(mac.platform == "macos" for mac in stored.with_connector(database, connector))


def _a_linux_app_with_commands(database: sqlite3.Connection) -> bool:
    """Whether a Linux app is remembered with Commands on, awake or asleep: it takes coding jobs.
    The engine's own Device on Linux is no app and runs no command."""
    return any(
        device.platform == "linux" and device.id != ENGINE_DEVICE_ID
        for device in stored.with_connector(database, "mac_commands")
    )


def _a_windows_app(database: sqlite3.Connection) -> bool:
    """Whether a Windows app is remembered, awake or asleep. The engine's own Device on a PC says
    Windows too, but it is no app."""
    return any(
        device.platform == "windows" and device.id != ENGINE_DEVICE_ID
        for device in stored.listed(database)
    )
