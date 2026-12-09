"""Work Atlas starts on its own searches the engine's own Device's folders where they really are,
such as OneDrive's Documents on Windows."""

import sys
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices, JsonObject
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.mac_files_own import open_folders
from atlas.tools.tool_context import ServiceContext, ToolContext


class _Line:
    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        return {}


@pytest.mark.skipif(sys.platform not in local_folders.PLATFORMS, reason="a Mac's are the app's")
def test_own_work_names_a_folder_the_system_keeps_elsewhere_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "dana"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(local_folders, "account_home", lambda: home)
    elsewhere = {"documents": home / "OneDrive" / "Documents"}
    monkeypatch.setitem(
        local_folders.PLATFORMS,
        sys.platform,
        replace(local_folders.PLATFORMS[sys.platform], located=elsewhere.get),
    )
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach(
            ENGINE_DEVICE_ID,
            name="This PC",
            platform="windows",
            connectors=["mac_files"],
            line=_Line(),
            files_open=["desktop", "documents"],
        )

        reach = open_folders(
            ToolContext("s-1", MemoryStore(), database, services=ServiceContext(devices=devices)),
            None,
        )

    assert reach is not None
    assert reach.folders == ["~/Desktop", "~/OneDrive/Documents"]
