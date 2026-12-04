"""The engine's own Device on the device line (`engine_files`), as `atlas serve` runs it: attached
where it owns its computer's files (`local_folders.owns_files_here`: a Self-hosted Atlas off a
Mac), with Files on while a folder of it is open, and told again at each pass when config.yaml
switches a folder or a folder comes or goes, as a Mac's switches are, so the Rolodex's readings
read a folder newly open
(docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md)."""

import socket
import sys
from pathlib import Path

from atlas.api.engine_files import EngineFiles
from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices, OnTheLine


class EngineDevice:
    """Keeps the engine's own Device on `devices`' line, on `platform` (`sys.platform`) with
    `home` the user's home folder (else `local_folders.home`, read at each pass) and `name` the
    computer's (else the platform's word for it, as "This PC", else its host name)."""

    def __init__(
        self,
        devices: Devices,
        *,
        platform: str = sys.platform,
        home: Path | None = None,
        name: str | None = None,
    ) -> None:
        self._devices = devices
        self._platform = platform
        self._home = home
        self._name = name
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
