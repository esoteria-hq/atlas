"""ListMachines where the engine's own Device reads a computer's files beside the app on it: one
computer, its files read through the engine's own Device, never a second computer with Files off
(live run 2026-12-04-06-14-08-209068 told the user of "the second registered computer, which has
Files switched off")."""

import socket

from fastapi.testclient import TestClient

from atlas import files_computer
from atlas.devices.devices import ENGINE_DEVICE_ID
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def test_the_app_and_the_engines_own_device_on_one_computer_are_one_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    files_computer.engine_reads_on("linux")
    with (
        mac_on_the_line(
            client, "mac_files", device_id=ENGINE_DEVICE_ID, name="framework", platform="linux"
        ),
        mac_on_the_line(client, device_id="pc-1", name="framework", platform="linux"),
    ):
        start_run(fake_openai, rpc, "ListMachines", {})
        rpc.events_until_complete()

    listed = tool_output(fake_openai)
    app = next(m for m in listed["machines"] if m["machineId"] == "pc-1")
    assert app["files"] == (
        "This computer's files are read through machineId engine: the same computer."
    )
    assert "Files tile" not in listed["message"]
    assert "machineId engine" in listed["message"]


def test_on_a_pc_the_app_and_this_pc_are_one_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # The engine's own Device on Windows is This PC; the app there says the PC's host name.
    files_computer.engine_reads_on("windows")
    with (
        mac_on_the_line(
            client, "mac_files", device_id=ENGINE_DEVICE_ID, name="This PC", platform="windows"
        ),
        mac_on_the_line(client, device_id="pc-1", name=socket.gethostname(), platform="windows"),
    ):
        start_run(fake_openai, rpc, "ListMachines", {})
        rpc.events_until_complete()

    listed = tool_output(fake_openai)
    app = next(m for m in listed["machines"] if m["machineId"] == "pc-1")
    assert app["files"] == (
        "This computer's files are read through machineId engine: the same computer."
    )
