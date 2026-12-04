"""The engine's own Device on the device line (`engine_files`), as `atlas serve` runs it: attached
where it owns its computer's files (`local_folders.owns_files_here`: a Self-hosted Atlas off a
Mac), with Files on while a folder of it is open, and told again at each pass when config.yaml
switches a folder or a folder comes or goes, as a Mac's switches are, so the Rolodex's readings
read a folder newly open; and what the model and the user call that computer
(`files_computer`: a computer, or a PC under Windows, and the Mac too while a Mac app has Files
on, even asleep)
(docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md)."""

import platform as platforms
import socket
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
    computer's (its host name) and `kernel` its kernel's release (`platform.release()`), which
    tells a Windows PC's Linux apart (`local_folders.computer_platform`)."""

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
            return
        home = self._home or local_folders.home()
        if self._files is None or self._files.home != home:
            self._files = EngineFiles(
                self._platform,
                home,
                name=self._name or socket.gethostname(),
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
        macs = [
            mac
            for mac in stored.with_connector(self._devices.database, "mac_files")
            if mac.platform == "macos"
        ]
        kernel = platforms.release() if self._kernel is None else self._kernel
        files_computer.engine_reads_on(
            local_folders.computer_platform(self._platform, kernel), beside_a_mac=bool(macs)
        )
