"""The engine's own Device comes on the line where it owns its computer's files (a Self-hosted
Atlas off a Mac), with Files on while a folder of it is open, and every Files ask reaches it as
it reaches a Mac."""

import base64
import json
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import config, config_profile, files_computer, paths
from atlas.api.engine_device import EngineDevice
from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices, NotAnswered
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools import coding_job_reads
from atlas.tools.registry import ToolContext, definitions
from atlas.tools.step_words import step_words
from atlas.tools.tool_context import ServiceContext
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.waits import until

pytestmark = pytest.mark.anyio


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "Documents" / "Acme notes.md").write_text("Dana runs ops at Acme.")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(config_profile, "_served_as", None)
    return home


@pytest.fixture
def devices() -> Iterator[Devices]:
    with closing(connect()) as database:
        yield Devices(database)


def own(devices: Devices) -> Any:
    return next(d for d in devices.switched_on("mac_files") if d.device_id == ENGINE_DEVICE_ID)


@pytest.mark.parametrize(("platform", "said"), [("linux", "linux"), ("win32", "windows")])
async def test_a_self_hosted_engine_off_a_mac_answers_for_its_computers_files(
    devices: Devices, home: Path, platform: str, said: str
) -> None:
    EngineDevice(devices, platform=platform, home=home, name="Framework").tick(0)

    answered = await devices.ask(
        "mac_files",
        "files.read",
        {"path": "~/Documents/Acme notes.md", "fingerprint": None, "offset": 0},
        within_s=5,
        changes=False,
    )

    assert (answered.device_id, answered.device_name) == (ENGINE_DEVICE_ID, "Framework")
    assert base64.b64decode(answered.result["data"]) == b"Dana runs ops at Acme."
    assert own(devices).platform == said
    assert devices.files_open()[0].files_open == frozenset({"documents"})


def test_on_a_mac_or_on_the_server_the_engine_answers_for_no_files(
    devices: Devices, home: Path
) -> None:
    EngineDevice(devices, platform="darwin", home=home, name="MacBook").tick(0)
    assert devices.on_line() == frozenset()

    config.serve_as("dana")
    EngineDevice(devices, platform="linux", home=home, name="atlas-dana").tick(0)
    assert devices.on_line() == frozenset()


async def test_a_folder_switched_off_or_on_is_told_at_the_next_tick(
    devices: Devices, home: Path
) -> None:
    engine = EngineDevice(devices, platform="linux", home=home, name="Framework")
    engine.tick(0)
    (home / "Downloads").mkdir()
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("files:\n  documents: off\n")

    engine.tick(1)

    assert own(devices).files_open == frozenset({"downloads"})
    assert own(devices).files_changed_at is not None

    paths.config_file().write_text("files: false\n")
    engine.tick(2)

    assert devices.switched_on("mac_files") == []
    with pytest.raises(NotAnswered) as refused:
        await devices.ask("mac_files", "files.changed", {}, within_s=5, changes=False)
    assert "the computer Atlas runs on" in str(refused.value)


@pytest.mark.parametrize(
    ("platform", "kernel", "word"),
    [
        ("darwin", "25.1.0", "Mac"),
        ("linux", "6.8.0-151-generic", "computer"),
        ("linux", "5.15.167.4-microsoft-standard-WSL2", "PC"),
    ],
    ids=["a Mac", "Linux or Docker", "WSL or Docker Desktop on Windows"],
)
def test_the_computer_whose_files_atlas_reads_is_called_as_the_desktop_calls_it(
    devices: Devices, home: Path, platform: str, kernel: str, word: str
) -> None:
    EngineDevice(devices, platform=platform, home=home, name="Framework", kernel=kernel).tick(0)

    assert files_computer.word() == word
    assert [d.platform for d in devices.switched_on("mac_files")] == (
        [] if platform == "darwin" else ["linux"]
    )


class _MacApp:
    async def ask(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return {}


def test_with_a_mac_app_on_the_line_the_files_stay_the_macs(devices: Devices, home: Path) -> None:
    engine = EngineDevice(devices, platform="linux", home=home, name="atlas-box", kernel="6.8.0")
    mac = devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_files"], line=_MacApp()
    )

    engine.tick(0)
    assert (files_computer.word(), files_computer.on_a_mac()) == ("Mac", True)

    devices.detach(mac)
    engine.tick(1)
    assert (files_computer.word(), files_computer.on_a_mac()) == ("Mac", True)

    mac = devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_files"], line=_MacApp()
    )
    devices.switched(mac, [])
    engine.tick(2)
    assert (files_computer.word(), files_computer.on_a_mac()) == ("computer", False)


def test_beside_a_mac_asleep_a_search_says_it_reads_the_computer_atlas_runs_on(
    devices: Devices, home: Path
) -> None:
    engine = EngineDevice(devices, platform="linux", home=home, name="atlas-box", kernel="6.8.0")
    mac = devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_files"], line=_MacApp()
    )
    devices.detach(mac)

    engine.tick(0)

    offered = {
        t["name"]: t for toolset in ("chat", "rolodex_reading") for t in definitions(toolset)
    }
    assert "machineId engine" in offered["SearchComputerFiles"]["description"]
    assert {"OpenComputerFile", "EditComputerFiles"} <= offered.keys()
    searched = step_words("SearchComputerFiles", {"words": "Acme", "machineId": ENGINE_DEVICE_ID})
    assert searched.did == "Searched files on your computer"


@pytest.mark.parametrize(
    ("connectors", "on_the_mac"), [(["mac_commands"], True), (["mac_files"], False)]
)
def test_shell_tells_of_a_command_on_a_mac_while_a_mac_app_runs_commands(
    devices: Devices, home: Path, connectors: list[str], on_the_mac: bool
) -> None:
    name_cloud_computer()
    engine = EngineDevice(devices, platform="linux", home=home, name="atlas-box", kernel="6.8.0")
    devices.attach("mac-1", name="MacBook", platform="macos", connectors=connectors, line=_MacApp())

    engine.tick(0)

    shell = next(t for t in definitions("chat") if t["name"] == "Shell")
    assert ("runs with zsh" in shell["description"], "plutil" in shell["description"]) == (
        on_the_mac,
        on_the_mac,
    )
    assert shell["description"].endswith("went to the background.") != on_the_mac
    ran = step_words("Shell", {"command": "ls", "machineId": "mac-1"})
    assert ran.did == "Ran a command on your Mac"


@pytest.mark.parametrize("toolset", ["chat", "wake_up"])
@pytest.mark.parametrize(
    ("connectors", "offered"),
    [([], False), (["mac_files"], False), (["mac_commands"], True)],
    ids=["Files and Commands off", "Files on, Commands off", "Commands on"],
)
def test_on_a_mac_with_no_cloud_computer_shell_is_offered_only_while_its_app_runs_commands(
    devices: Devices, home: Path, toolset: str, connectors: list[str], offered: bool
) -> None:
    devices.attach("mac-1", name="MacBook", platform="macos", connectors=connectors, line=_MacApp())

    EngineDevice(devices, platform="darwin", home=home).tick(0)

    shell = [t for t in definitions(toolset) if t["name"] == "Shell"]
    assert bool(shell) == offered
    assert all("machineId" in t["parameters"]["properties"] for t in shell)


def test_on_a_pc_shell_tells_of_no_mac_and_a_command_runs_on_the_pc(
    devices: Devices, home: Path
) -> None:
    name_cloud_computer()
    engine = EngineDevice(devices, platform="win32", home=home)
    devices.attach(
        "pc-1", name="DESKTOP-1", platform="windows", connectors=["mac_commands"], line=_MacApp()
    )

    engine.tick(0)

    shell = next(t for t in definitions("chat") if t["name"] == "Shell")
    assert "zsh" not in shell["description"]
    ran = step_words("Shell", {"command": "dir", "machineId": "pc-1"})
    assert ran.did == "Ran a command on your PC"


GLANCES = {"SearchGlances", "ReadGlance"}


@pytest.mark.parametrize(
    ("platform", "app", "offered"),
    [
        ("linux", ("macos", ["mac_files"]), True),
        ("win32", ("windows", list[str]()), True),
        ("linux", None, False),
        ("win32", None, False),
        ("linux", ("linux", list[str]()), False),
    ],
    ids=[
        "a Mac app",
        "a Windows app, Glances still off",
        "Linux with no app",
        "a PC with only the engine's own Device",
        "a Linux app",
    ],
)
def test_glances_are_offered_where_an_app_that_records_them_is_the_users(
    devices: Devices,
    home: Path,
    platform: str,
    app: tuple[str, list[str]] | None,
    offered: bool,
) -> None:
    engine = EngineDevice(devices, platform=platform, home=home, name="Framework", kernel="6.8.0")
    if app is not None:
        said, connectors = app
        devices.detach(
            devices.attach(
                "app-1", name="Desk", platform=said, connectors=connectors, line=_MacApp()
            )
        )

    engine.tick(0)

    names = {tool["name"] for tool in definitions("chat")}
    assert (names >= GLANCES, bool(GLANCES & names)) == (offered, offered)


def test_on_the_server_beside_only_a_windows_pc_shell_takes_no_machine_id(
    devices: Devices, home: Path
) -> None:
    config.serve_as("dana")
    name_cloud_computer()
    devices.attach("pc-1", name="Dana's PC", platform="windows", connectors=[], line=_MacApp())

    EngineDevice(devices, platform="linux", home=home, name="atlas-dana").tick(0)

    shell = next(t for t in definitions("chat") if t["name"] == "Shell")
    assert "machineId" not in shell["parameters"]["properties"]
    assert "It runs in a sealed box" not in shell["description"]
    assert not files_computer.on_a_mac()


@pytest.mark.parametrize(
    ("remembered", "offered"),
    [
        ([("pc-1", "windows")], True),
        ([], True),
        ([("box-1", "linux")], False),
    ],
    ids=["only a Windows PC", "no computer yet", "only a Linux app"],
)
def test_on_the_server_glances_are_offered_where_an_app_that_records_them_is_the_users(
    devices: Devices, home: Path, remembered: list[tuple[str, str]], offered: bool
) -> None:
    config.serve_as("dana")
    for device_id, platform in remembered:
        devices.attach(device_id, name=device_id, platform=platform, connectors=[], line=_MacApp())

    EngineDevice(devices, platform="linux", home=home, name="atlas-dana").tick(0)

    names = {tool["name"] for tool in definitions("chat")}
    assert (names >= GLANCES, bool(GLANCES & names)) == (offered, offered)


_WITH_A_MAC: list[list[tuple[str, str, list[str]]]] = [
    [],
    [("mac-1", "macos", [])],
    [("pc-1", "windows", ["mac_commands"]), ("mac-1", "macos", [])],
]


@pytest.mark.parametrize(
    "remembered",
    _WITH_A_MAC,
    ids=["no computer yet", "a Mac with Files and Commands off", "a PC and a Mac"],
)
def test_on_the_server_a_mac_app_keeps_shells_mac_path(
    devices: Devices, home: Path, remembered: list[tuple[str, str, list[str]]]
) -> None:
    config.serve_as("dana")
    name_cloud_computer()
    before = next(t for t in definitions("chat") if t["name"] == "Shell")
    for device_id, platform, connectors in remembered:
        devices.attach(
            device_id, name=device_id, platform=platform, connectors=connectors, line=_MacApp()
        )

    EngineDevice(devices, platform="linux", home=home, name="atlas-dana").tick(0)

    assert next(t for t in definitions("chat") if t["name"] == "Shell") == before
    assert "machineId" in before["parameters"]["properties"]
    assert (files_computer.word(), files_computer.on_a_mac()) == ("Mac", True)


@pytest.mark.parametrize(
    ("remembered", "computer"),
    [
        ([], "Mac"),
        ([("mac-1", "macos")], "Mac"),
        ([("box-1", "linux")], "computer"),
        ([("mac-1", "macos"), ("box-1", "linux")], "computer"),
    ],
    ids=["no computer yet", "a Mac app", "only a Linux app", "a Mac and a Linux app"],
)
def test_on_the_server_a_coding_job_is_said_to_run_on_the_computer_whose_app_takes_it(
    devices: Devices, home: Path, remembered: list[tuple[str, str]], computer: str
) -> None:
    config.serve_as("dana")
    for device_id, platform in remembered:
        devices.attach(
            device_id,
            name=device_id,
            platform=platform,
            connectors=["mac_commands"],
            line=_MacApp(),
        )

    EngineDevice(devices, platform="linux", home=home, name="atlas-dana").tick(0)

    coding = next(t for t in definitions("chat") if t["name"] == "CodingAgent")
    assert f'("do it on my {computer}":' in coding["description"]


def test_beside_a_linux_app_on_its_own_computer_only_the_app_takes_coding_jobs(
    devices: Devices, home: Path
) -> None:
    # The engine's own Device reads files and runs no command: it is no place for a coding job.
    devices.attach(
        "box-1", name="Framework", platform="linux", connectors=["mac_commands"], line=_MacApp()
    )
    EngineDevice(devices, platform="linux", home=home, name="Framework", kernel="6.8.0").tick(0)
    context = ToolContext(
        "linux-app", MemoryStore(), devices.database, services=ServiceContext(devices=devices)
    )

    places = json.loads(coding_job_reads.places({}, context))["places"]

    assert [(each["device_id"], each["ready"]) for each in places] == [("box-1", True)]
    assert files_computer.coding_computer() == "Linux computer"


@pytest.fixture
def app_options(home: Path) -> dict[str, Any]:
    return {"own_work": {"engine_files"}}


@pytest.mark.skipif(
    sys.platform not in local_folders.PLATFORMS, reason="a Mac's files are the Atlas app's"
)
def test_the_engine_with_its_own_files_serves_them_to_the_website(rpc: Rpc) -> None:
    def read() -> dict[str, Any] | None:
        try:
            return rpc.call("mac_file.read", {"path": "~/Documents/Acme notes.md"})
        except RpcError:
            return None

    answer = until(read)

    assert answer["device_id"] == ENGINE_DEVICE_ID
    assert base64.b64decode(answer["data"]) == b"Dana runs ops at Acme."


async def test_files_home_in_config_yaml_moves_what_the_engine_reads(
    devices: Devices, home: Path, tmp_path: Path
) -> None:
    engine = EngineDevice(devices, platform="linux", name="Framework")
    engine.tick(0)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "Desktop").mkdir(parents=True)
    (elsewhere / "Desktop" / "brief.md").write_text("Elsewhere's brief.")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(f"files:\n  home: {elsewhere}\n")

    engine.tick(1)
    answered = await devices.ask(
        "mac_files",
        "files.read",
        {"path": "~/Desktop/brief.md", "fingerprint": None, "offset": 0},
        within_s=5,
        changes=False,
    )

    assert base64.b64decode(answered.result["data"]) == b"Elsewhere's brief."
    assert own(devices).files_open == frozenset({"desktop"})


def test_on_a_pc_the_engine_names_its_device_this_pc(devices: Devices, home: Path) -> None:
    EngineDevice(devices, platform="win32", home=home).tick(0)

    assert own(devices).name == "This PC"


def test_a_self_hosted_linux_engine_beside_a_mac_with_apps_alone_recognizes_the_mac_for_apps(
    devices: Devices, home: Path
) -> None:
    engine = EngineDevice(devices, platform="linux", home=home, name="atlas-box", kernel="6.8.0")
    devices.attach(
        "mac-1", name="MacBook", platform="macos", connectors=["mac_apps"], line=_MacApp()
    )

    engine.tick(0)

    assert files_computer.apps_computer() == "Mac"
    assert not files_computer.on_a_mac()
    assert not files_computer.commands_on_a_mac()
    assert files_computer.an_app_records_glances()

    devices.attach(
        "pc-1", name="Work PC", platform="windows", connectors=["mac_apps"], line=_MacApp()
    )
    engine.tick(1)

    assert files_computer.apps_computer() == "computer"


def test_a_linux_desktop_app_sets_apps_computer_to_computer_without_glances(
    devices: Devices, home: Path
) -> None:
    engine = EngineDevice(devices, platform="linux", home=home, name="atlas-box", kernel="6.8.0")
    engine.tick(0)
    assert files_computer.apps_computer() is None

    devices.attach(
        "linux-1", name="Workstation", platform="linux", connectors=["mac_apps"], line=_MacApp()
    )
    engine.tick(1)

    assert files_computer.apps_computer() == "computer"
    assert not files_computer.on_a_mac()
    assert not files_computer.an_app_records_glances()
