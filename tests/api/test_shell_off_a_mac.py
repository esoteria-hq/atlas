"""Shell with the machineId of a computer that isn't a Mac is refused as only a Mac's, never told to
switch on a Commands tile that computer doesn't have (live DeepSeek run 2026-12-04-12-30-32-2995283
on Linux called Shell with machineId engine, then the Linux app's, was told both times to switch
Commands on there, and told the user so)."""

import re

import pytest
from fastapi.testclient import TestClient

from atlas import files_computer
from atlas.devices.devices import ENGINE_DEVICE_ID
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("machine_id", [ENGINE_DEVICE_ID, "pc-1"])
def test_shell_on_linux_is_refused_as_only_a_macs(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, machine_id: str
) -> None:
    with (
        mac_on_the_line(
            client, "mac_files", device_id=ENGINE_DEVICE_ID, name="esoteria-dev", platform="linux"
        ),
        mac_on_the_line(client, device_id="pc-1", name="esoteria-dev", platform="linux"),
    ):
        called = run_tool(
            fake_openai, rpc, "Shell", {"command": "ls", "machineId": machine_id}
        ).result

    assert re.search(r"\bonly\b.*\bMac\b", called["error"])
    assert "tile" not in called["error"]


def test_shell_on_windows_points_to_run_computer_command(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, device_id="pc-1", name="PC", platform="windows"):
        called = run_tool(fake_openai, rpc, "Shell", {"command": "dir", "machineId": "pc-1"}).result

    assert "RunComputerCommand" in called["error"]


def test_shell_on_a_mac_with_commands_off_says_where_to_switch_it_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        called = run_tool(fake_openai, rpc, "Shell", {"command": "ls", "machineId": "mac-1"}).result

    assert called["error"] == (
        "Commands isn't switched on for Rowan's MacBook Pro. They can switch it on in Atlas on that"
        " computer: Connectors, Add an app, the Commands tile."
    )


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_shell_with_no_cloud_computer_off_a_mac_says_no_command_runs(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, platform: str
) -> None:
    files_computer.engine_reads_on(platform)

    called = run_tool(fake_openai, rpc, "Shell", {"command": "df -h"}).result

    assert "no cloud computer" in called["error"]
    assert "Mac" not in called["error"]
    assert "machineId" not in called["error"]


def test_shell_with_no_cloud_computer_beside_a_mac_running_commands_points_to_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True, mac_commands=True)

    called = run_tool(fake_openai, rpc, "Shell", {"command": "df -h"}).result

    assert "To run a command on the user's Mac instead" in called["error"]


def test_shell_with_no_cloud_computer_beside_a_pc_running_commands_points_to_run_computer_command(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    files_computer.engine_reads_on("windows")
    with mac_on_the_line(client, "mac_commands", device_id="pc-1", name="PC", platform="windows"):
        called = run_tool(fake_openai, rpc, "Shell", {"command": "dir"}).result

    assert "RunComputerCommand" in called["error"]
    assert "runs none on the user's own computers" not in called["error"]
