"""What ListMachines tells the model of Commands: Shell's machineId runs only on a Mac with
Commands switched on, so the words that Shell needs Commands come only where a Mac is listed, or
say it is a Mac's (live DeepSeek run on a Self-hosted Atlas on Linux told the user browser history
"needs Commands switched on for that computer", where Linux has no Commands)."""

import re

from fastapi.testclient import TestClient

from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.tools.declarations import description_of
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

_MAC_ALONE = (
    "1 registered. Shell needs Commands switched on there, Read and the copy tools Files; the user"
    " switches them on in Atlas on that computer: Connectors, Add an app, the Commands tile and"
    " the Files tile."
)


def _claims_without_a_mac(words: str) -> list[str]:
    """Each clause of `words` that says Shell needs Commands and names no Mac."""
    return [
        clause
        for clause in re.split(r"[.:]\s", words)
        if "Shell needs Commands" in clause and not re.search(r"\bMac\b", clause)
    ]


def test_on_linux_alone_the_message_says_nothing_of_commands(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with (
        mac_on_the_line(
            client, "mac_files", device_id=ENGINE_DEVICE_ID, name="esoteria-dev", platform="linux"
        ),
        mac_on_the_line(client, device_id="pc-1", name="esoteria-dev", platform="linux"),
    ):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    assert "Commands" not in listed["message"]
    assert "Read reaches the files of esoteria-dev through machineId engine" in listed["message"]


def _shell_without_a_mac(words: str) -> list[str]:
    """Each clause of `words` that tells of Shell and names no Mac."""
    return [
        clause
        for clause in re.split(r"[.:;]\s", words)
        if "Shell" in clause and not re.search(r"\bMac\b", clause)
    ]


def test_a_mac_beside_the_engines_own_device_still_needs_commands_for_shell(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with (
        mac_on_the_line(
            client, "mac_files", device_id=ENGINE_DEVICE_ID, name="esoteria-dev", platform="linux"
        ),
        mac_on_the_line(client, "mac_commands", "mac_files"),
    ):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    assert "Commands switched on there" in listed["message"]
    assert _shell_without_a_mac(listed["message"]) == []


def test_a_windows_pc_with_commands_beside_a_mac_is_never_offered_shell(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Live 2026-12-04 (run 2026-12-04-13-02-42-3361040) DeepSeek passed the PC's machineId to
    # Shell when this said "Shell needs Commands switched on there" beside a PC with Commands on.
    with (
        mac_on_the_line(client, "mac_files"),
        mac_on_the_line(client, "mac_commands", device_id="pc-1", name="PC", platform="windows"),
    ):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    assert _shell_without_a_mac(listed["message"]) == []


def test_a_mac_alone_is_told_shell_needs_commands_as_before(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", "mac_files"):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    assert listed["message"] == _MAC_ALONE


def test_a_computer_that_is_no_mac_is_never_told_shell_needs_commands(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", device_id="pc-1", platform="windows"):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    assert _claims_without_a_mac(listed["message"]) == []


def _read_needs_files(words: str) -> bool:
    """Whether `words` say Read needs Files in a clause of its own, said of any computer, never of
    a Mac alone."""
    read = [
        clause
        for clause in re.split(r"[.;]\s", words)
        if re.search(r"\bRead\b", clause) and "Files" in clause
    ]
    return bool(read) and not any(re.search(r"\bMac\b", clause) for clause in read)


def test_a_windows_pc_alone_is_told_read_needs_files_there(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files", device_id="pc-1", name="PC", platform="windows"):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    assert _read_needs_files(listed["message"])
    assert _shell_without_a_mac(listed["message"]) == []


def test_the_description_says_shell_needs_commands_only_of_a_mac() -> None:
    description = description_of("ListMachines")

    assert description is not None and "Commands" in description
    assert _claims_without_a_mac(description) == []
    assert _shell_without_a_mac(description) == []
    assert _read_needs_files(description)
