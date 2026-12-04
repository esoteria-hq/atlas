"""Where the engine's own Device reads the user's files (a Self-hosted Atlas off a Mac), the Files
tools tell the model and the user of the user's computer, or PC, never of a Mac or Spotlight; on a
Mac they say what they always said
(docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md)."""

import json
import re

import pytest

from atlas import files_computer
from atlas.tools.registry import JsonObject, definitions
from atlas.tools.step_words import step_words

# The tools that find, list and read the user's files, and those that name them.
FILES_TOOLS = ("SearchMacFiles", "ListMacFolder", "ListChangedMacDocuments", "Read", "SearchFiles")
# What a Mac alone has: Spotlight, iCloud Drive, macOS, a Mac.
A_MACS = re.compile(r"\bMacs?\b|Spotlight|iCloud|macOS|Finder")
# The Files tools that open or change a file, which only a Mac's Atlas does.
CHANGES = ("OpenMacFile", "EditMacFiles", "CopyFromCloudComputer")


def offered(*toolsets: str) -> dict[str, JsonObject]:
    return {tool["name"]: tool for toolset in toolsets for tool in definitions(toolset)}


@pytest.mark.parametrize(("platform", "word"), [("linux", "computer"), ("windows", "PC")])
def test_off_a_mac_the_files_tools_name_the_users_computer(platform: str, word: str) -> None:
    files_computer.engine_reads_on(platform)

    tools = offered("chat", "rolodex_reading")

    for name in FILES_TOOLS:
        said = json.dumps(tools[name])
        assert not A_MACS.search(said), f"{name} says {A_MACS.search(said)}: {said}"
    assert f"the user's {word}" in tools["SearchMacFiles"]["description"]
    assert f"the user's {word}" in tools["Read"]["description"]
    assert not set(CHANGES) & tools.keys()


@pytest.mark.parametrize(("platform", "word"), [("linux", "computer"), ("windows", "PC")])
def test_off_a_mac_the_user_reads_their_computers_name_on_each_step(
    platform: str, word: str
) -> None:
    files_computer.engine_reads_on(platform)

    assert step_words("SearchMacFiles", {"words": "Acme"}).doing == (
        f"Searching files on your {word}"
    )
    assert step_words("ListMacFolder", {"path": "~"}).did == f"Looked in a folder on your {word}"
    assert step_words("Read", {"path": "~/a.md", "machineId": "engine"}).doing == (
        f"Reading a file on your {word}"
    )
    assert step_words("ListChangedMacDocuments", {}).doing == (
        f"Looking for new documents on your {word}"
    )


def test_on_a_mac_the_files_tools_say_what_they_said() -> None:
    tools = offered("chat", "rolodex_reading")

    assert tools["SearchMacFiles"]["description"].startswith(
        "Find files anywhere on the user's Mac with its Spotlight"
    )
    assert "On the user's Mac, Read reads the words of a PDF" in tools["Read"]["description"]
    assert "Not for files on the user's Mac (SearchMacFiles)" in tools["SearchFiles"]["description"]
    assert "(switched on on their Mac)" in tools["ListChangedMacDocuments"]["description"]
    assert set(CHANGES) <= offered("chat").keys() | {"CopyFromCloudComputer"}
    assert step_words("SearchMacFiles", {"words": "Acme"}).doing == "Searching files on your Mac"
    assert step_words("Read", {"path": "~/a.md", "machineId": "mac-1"}).doing == (
        "Reading a file on your Mac"
    )
