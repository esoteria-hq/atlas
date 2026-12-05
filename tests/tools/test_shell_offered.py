"""Shell offers a command on one of the user's computers (its `machineId`) only where a Mac app
runs it: off a Mac, beside a Windows PC whose Commands runs only RunComputerCommand, the model is
never told to pass one. Live 2026-12-04 (run 2026-12-04-12-30-32-2995283) a Self-hosted Linux
engine beside a Windows PC offered Shell's machineId, and DeepSeek called Shell with the PC's id
and a PowerShell command before falling back to RunMacCommand (RunComputerCommand now)."""

import pytest

from atlas import files_computer
from atlas.tools.registry import JsonObject, definitions
from atlas.tools.toolsets import TOOLSETS, tools_in

SHELL_TOOLSETS = sorted(name for name in TOOLSETS if "Shell" in tools_in(name))
# What Shell's description tells the model of the user's computers while a Mac app runs Shell.
MACHINE_PARAGRAPH = (
    "Omit machineId to run on your cloud computer. To run on one of the user's computers"
    " instead, call ListMachines and pass its machineId. Machine-targeted commands use that"
    " computer's filesystem and require the user's local-tool approval."
)
MACHINE_ID: JsonObject = {
    "type": "string",
    "description": "Registered machine identifier, from ListMachines. Omit for the cloud computer.",
}


def _shell(toolset: str) -> JsonObject:
    return next(tool for tool in definitions(toolset) if tool["name"] == "Shell")


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("toolset", SHELL_TOOLSETS)
def test_where_no_mac_app_runs_commands_shell_offers_no_machine_id(
    toolset: str, platform: str
) -> None:
    # A Windows PC with Commands on leaves this so: only a Mac app runs Shell's commands.
    files_computer.engine_reads_on(platform, beside_a_mac=True)

    shell = _shell(toolset)

    assert "machineId" not in shell["parameters"]["properties"]
    assert "machineId" not in shell["description"]
    assert "ListMachines" not in shell["description"]
    assert {"command", "working_directory", "block_until_ms", "description", "watch"} <= set(
        shell["parameters"]["properties"]
    )
    assert shell["parameters"]["required"] == ["command"]
    assert "On the cloud computer a command starts in this task's folder" in shell["description"]


@pytest.mark.parametrize("mac_commands", ["hosted", "beside a Self-hosted engine"])
@pytest.mark.parametrize("toolset", SHELL_TOOLSETS)
def test_where_a_mac_app_runs_commands_shell_offers_its_machine_id(
    toolset: str, mac_commands: str
) -> None:
    if mac_commands != "hosted":
        files_computer.engine_reads_on("linux", mac_commands=True)

    shell = _shell(toolset)

    assert shell["parameters"]["properties"]["machineId"] == MACHINE_ID
    assert MACHINE_PARAGRAPH in shell["description"]
    assert "It runs in a sealed box" in shell["description"]
