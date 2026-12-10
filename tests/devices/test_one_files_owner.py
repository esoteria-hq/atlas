"""One owner of a computer's files: the Atlas app on a Mac, the engine's own Device anywhere else,
never both (docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md)."""

from collections.abc import Iterator
from contextlib import closing
from types import SimpleNamespace
from typing import cast

import pytest

from atlas import files_computer, paths
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices, JsonObject, NotAnswered
from atlas.store.db import connect
from atlas.tools.on_the_mac import used_last
from atlas.tools.registry import ToolContext, off_the_line
from atlas.tools.tool_context import ServiceContext

pytestmark = pytest.mark.anyio


class _Line:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        self.asked.append(method)
        return {"files": [], "cursor": None}


@pytest.fixture
def devices() -> Iterator[Devices]:
    with closing(connect()) as database:
        yield Devices(database)


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_an_app_off_a_mac_never_answers_for_files(devices: Devices, platform: str) -> None:
    app = devices.attach(
        "pc-1",
        name="Framework",
        platform=platform,
        connectors=["mac_files", "obsidian"],
        line=_Line(),
        files_open=["documents"],
    )
    devices.switched(app, ["mac_files", "obsidian"], ["documents"])

    assert app.connectors == frozenset({"obsidian"})
    assert devices.switched_on("mac_files") == []
    assert devices.files_open() == []


async def test_the_engine_answers_for_its_computers_files_beside_an_app_on_it(
    devices: Devices,
) -> None:
    engine, app = _Line(), _Line()
    devices.attach(
        ENGINE_DEVICE_ID,
        name="Framework",
        platform="linux",
        connectors=["mac_files"],
        line=engine,
        files_open=["documents"],
    )
    app_device = devices.attach(
        "pc-1", name="Framework", platform="linux", connectors=["mac_files"], line=app
    )
    devices.active(app_device)

    answered = await devices.ask("mac_files", "files.changed", {}, within_s=5, changes=False)

    assert answered.device_id == ENGINE_DEVICE_ID
    assert (engine.asked, app.asked) == (["files.changed"], [])


def test_a_mac_app_answers_for_its_own_files(devices: Devices) -> None:
    mac = devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_files"], line=_Line()
    )

    assert mac.connectors == frozenset({"mac_files"})


async def test_with_files_off_where_the_engine_runs_the_refusal_says_where_to_switch_it_on(
    devices: Devices,
) -> None:
    devices.attach(
        ENGINE_DEVICE_ID, name="Framework", platform="linux", connectors=[], line=_Line()
    )

    with pytest.raises(NotAnswered) as refused:
        await devices.ask("mac_files", "files.changed", {}, within_s=5, changes=False)
    with pytest.raises(NotAnswered) as named:
        await devices.ask(
            "mac_files", "files.read", {}, within_s=5, changes=False, device_id=ENGINE_DEVICE_ID
        )

    for words in (str(refused.value), str(named.value)):
        assert words == (
            "Files has no folder to read on Framework, the computer Atlas runs on: ~/Desktop,"
            " ~/Documents and ~/Downloads are switched off in Atlas's settings file"
            f" ({paths.config_file()}, under files:) or aren't there. The user can switch them"
            f" on there, or, in Docker, mount their documents at {paths.mounted_documents()}."
        )
        assert "Mac" not in words


async def test_a_computer_named_with_files_off_is_switched_on_in_atlas_on_that_computer(
    devices: Devices,
) -> None:
    devices.attach(ENGINE_DEVICE_ID, name="Server", platform="linux", connectors=[], line=_Line())
    devices.attach("pc-1", name="Framework", platform="linux", connectors=[], line=_Line())

    with pytest.raises(NotAnswered) as refused:
        await devices.ask(
            "mac_files", "files.read", {}, within_s=5, changes=False, device_id="pc-1"
        )

    assert str(refused.value) == (
        "Files isn't switched on for Framework. They can switch it on in Atlas on that computer:"
        " Connectors, Add an app, the Files tile."
    )


async def test_the_engines_own_device_is_reached_by_its_name_as_well_as_its_id(
    devices: Devices,
) -> None:
    engine, app = _Line(), _Line()
    devices.attach(
        ENGINE_DEVICE_ID, name="framework", platform="linux", connectors=["mac_files"], line=engine
    )
    devices.attach("pc-1", name="framework", platform="linux", connectors=[], line=app)

    answered = await devices.ask(
        "mac_files", "files.read", {}, within_s=5, changes=False, device_id="Framework"
    )

    assert answered.device_id == ENGINE_DEVICE_ID
    assert (engine.asked, app.asked) == (["files.read"], [])


async def test_off_a_mac_a_machine_id_no_computer_has_is_told_the_ids_there_are(
    devices: Devices,
) -> None:
    files_computer.engine_reads_on("linux")
    devices.attach(
        ENGINE_DEVICE_ID, name="framework", platform="linux", connectors=["mac_files"], line=_Line()
    )

    with pytest.raises(NotAnswered) as refused:
        await devices.ask(
            "mac_files", "files.read", {}, within_s=5, changes=False, device_id="MacBook Pro"
        )

    assert str(refused.value) == (
        "MacBook Pro is no machineId of the user's computers. framework's is engine: pass that"
        " as machineId, or leave machineId out."
    )
    assert not refused.value.away


def test_a_file_opened_or_changed_goes_to_the_mac_never_to_the_engines_own_device(
    devices: Devices,
) -> None:
    devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_files"], line=_Line()
    )
    engine = devices.attach(
        ENGINE_DEVICE_ID, name="atlas-box", platform="linux", connectors=["mac_files"], line=_Line()
    )
    devices.active(engine)

    assert (
        used_last(
            cast(ToolContext, SimpleNamespace(services=ServiceContext(devices=devices))),
            "mac_files",
        )
        == "mac-1"
    )


def test_while_the_mac_sleeps_its_own_file_tools_are_held_back_though_the_engine_reads_files(
    devices: Devices,
) -> None:
    mac = devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_files"], line=_Line()
    )
    devices.detach(mac)
    devices.attach(
        ENGINE_DEVICE_ID, name="atlas-box", platform="linux", connectors=["mac_files"], line=_Line()
    )

    assert off_the_line(["OpenComputerFile", "SearchComputerFiles"], devices, asked=True) == {
        "OpenComputerFile"
    }


def test_non_mac_desktop_app_opens_files_without_owning_mac_files(devices: Devices) -> None:
    devices.attach(
        ENGINE_DEVICE_ID,
        name="Framework",
        platform="linux",
        connectors=["mac_files"],
        line=_Line(),
        files_open=["documents"],
    )
    app = devices.attach(
        "pc-1", name="Framework", platform="linux", connectors=["mac_files"], line=_Line()
    )

    assert "mac_files" not in app.connectors
    assert [d.device_id for d in devices.switched_on("mac_files")] == [ENGINE_DEVICE_ID]
    assert [d.device_id for d in devices.desktop_apps()] == ["pc-1"]
