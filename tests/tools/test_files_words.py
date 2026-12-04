"""Where the engine's own Device reads the user's files (a Self-hosted Atlas off a Mac), the Files
tools tell the model and the user of the user's computer, or PC, never of a Mac or Spotlight; on a
Mac they say what they always said
(docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md)."""

import json
import re

import pytest

from atlas import files_computer
from atlas.harness.chat_sections import people_and_companies
from atlas.harness.rolodex_prompt import how_a_reading_goes
from atlas.memory.evidence import said_words
from atlas.tools.capabilities import capability_line
from atlas.tools.registry import JsonObject, definitions
from atlas.tools.step_words import step_words
from atlas.tools.toolsets import tools_in

# The tools that find, list and read the user's files, and those that name them.
FILES_TOOLS = (
    "SearchComputerFiles",
    "ListComputerFolder",
    "ListChangedComputerDocuments",
    "Read",
    "SearchFiles",
)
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
    assert f"the user's {word}" in tools["SearchComputerFiles"]["description"]
    assert f"the user's {word}" in tools["Read"]["description"]
    assert not set(CHANGES) & tools.keys()


@pytest.mark.parametrize(("platform", "word"), [("linux", "computer"), ("windows", "PC")])
def test_off_a_mac_the_user_reads_their_computers_name_on_each_step(
    platform: str, word: str
) -> None:
    files_computer.engine_reads_on(platform)

    assert step_words("SearchComputerFiles", {"words": "Acme"}).doing == (
        f"Searching files on your {word}"
    )
    assert (
        step_words("ListComputerFolder", {"path": "~"}).did == f"Looked in a folder on your {word}"
    )
    assert step_words("Read", {"path": "~/a.md", "machineId": "engine"}).doing == (
        f"Reading a file on your {word}"
    )
    assert step_words("ListChangedComputerDocuments", {}).doing == (
        f"Looking for new documents on your {word}"
    )


def test_on_a_mac_the_files_tools_say_what_they_said() -> None:
    tools = offered("chat", "rolodex_reading")

    assert tools["SearchComputerFiles"]["description"].startswith(
        "Find files anywhere on the user's Mac with its Spotlight"
    )
    assert "On the user's Mac, Read reads the words of a PDF" in tools["Read"]["description"]
    assert (
        "Not for files on the user's Mac (SearchComputerFiles)"
        in tools["SearchFiles"]["description"]
    )
    assert "(switched on on their Mac)" in tools["ListChangedComputerDocuments"]["description"]
    assert set(CHANGES) <= offered("chat").keys() | {"CopyFromCloudComputer"}
    assert (
        step_words("SearchComputerFiles", {"words": "Acme"}).doing == "Searching files on your Mac"
    )
    assert step_words("Read", {"path": "~/a.md", "machineId": "mac-1"}).doing == (
        "Reading a file on your Mac"
    )


@pytest.mark.parametrize(("platform", "word"), [("linux", "computer"), ("windows", "PC")])
def test_off_a_mac_what_atlas_can_do_and_where_it_heard_name_the_users_computer(
    platform: str, word: str
) -> None:
    files_computer.engine_reads_on(platform)

    assert f"{word} files" in capability_line(tools_in("chat"))
    assert "Mac files" not in capability_line(tools_in("chat"))
    assert said_words("heard", "mac_files") == f"heard in your files on this {word}"
    kept = people_and_companies(tools_in("chat"))
    assert f"Slack and the documents on the user's {word}." in kept
    assert "Slack and Mac" not in kept
    assert f"the documents on the user's {word}" in how_a_reading_goes(
        ["ListChangedComputerDocuments"]
    )


def test_on_a_mac_what_atlas_can_do_and_where_it_heard_say_mac() -> None:
    assert "Mac files" in capability_line(tools_in("chat"))
    assert said_words("heard", "mac_files") == "heard in your files on this Mac"
    assert "calendar, CRM, Slack and Mac." in people_and_companies(tools_in("chat"))
    assert "the documents on the user's Mac" in how_a_reading_goes(["ListChangedComputerDocuments"])
    assert "the source tools (the user's mail, calendar and the documents on the user's Mac)" in (
        how_a_reading_goes(
            ["SearchEmailThreads", "ListCalendarEvents", "ListChangedComputerDocuments"]
        )
    )
    assert "the source tools (the documents on the user's Mac and files the user handed in)" in (
        how_a_reading_goes(["ListChangedComputerDocuments", "ReadRolodexUpload"])
    )


def test_beside_a_mac_the_files_tools_name_the_mac_and_the_computer_atlas_runs_on() -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)

    tools = offered("chat", "rolodex_reading")

    for name in ("SearchComputerFiles", "ListComputerFolder", "Read"):
        said = tools[name]["description"]
        assert "the user's Mac" in said, f"{name}: {said}"
        assert "machineId engine" in said and "the computer Atlas runs on" in said, said
    assert "Spotlight" not in tools["SearchComputerFiles"]["description"].partition("engine")[2]
    assert set(CHANGES) - {"CopyFromCloudComputer"} <= tools.keys()


def test_beside_a_mac_each_step_names_the_computer_its_machine_id_goes_to() -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)

    def did(name: str, **arguments: str) -> str:
        return step_words(name, {"path": "~/a.md", "words": "Acme", **arguments}).did

    assert did("SearchComputerFiles", machineId="engine") == "Searched files on your computer"
    assert did("SearchComputerFiles", machineId="mac-1") == "Searched files on your Mac"
    assert did("SearchComputerFiles") == "Searched files on your computers"
    assert did("ListComputerFolder", machineId="engine") == "Looked in a folder on your computer"
    assert did("Read", machineId="engine") == "Read a file on your computer"
    assert did("Read", machineId="mac-1") == "Read a file on your Mac"


@pytest.mark.parametrize(("platform", "word"), [("linux", "computer"), ("windows", "PC")])
def test_off_a_mac_a_glances_step_names_the_users_computer(platform: str, word: str) -> None:
    files_computer.engine_reads_on(platform)

    assert step_words("SearchGlances", {"query": "Acme"}).did == (
        f"Searched what you looked at on your {word}"
    )
    assert step_words("ReadGlance", {"id": "g1"}).did == (
        f"Read something you looked at on your {word}"
    )


def test_on_a_mac_a_glances_step_says_mac() -> None:
    assert step_words("SearchGlances", {"query": "Acme"}).did == (
        "Searched what you looked at on your Mac"
    )


def test_beside_a_mac_listing_a_folder_reads_as_sentences() -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)

    said = offered("chat")["ListComputerFolder"]["description"]

    assert "Mac With" not in said and "their" not in said, said
    assert "anywhere on the user's Mac (~ is the user's home folder). With machineId engine" in said


def test_glances_are_offered_only_where_an_app_can_record_them() -> None:
    assert {"SearchGlances", "ReadGlance"} <= offered("chat").keys()

    files_computer.engine_reads_on("linux")
    assert not {"SearchGlances", "ReadGlance"} & offered("chat").keys()

    files_computer.engine_reads_on("linux", beside_a_mac=True)
    assert {"SearchGlances", "ReadGlance"} <= offered("chat").keys()

    files_computer.engine_reads_on("windows", beside_a_windows_app=True)
    assert {"SearchGlances", "ReadGlance"} <= offered("chat").keys()


def test_beside_a_mac_the_rolodex_and_memory_name_both_computers_not_the_mac_alone() -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)

    kept = people_and_companies(tools_in("chat"))
    reading = how_a_reading_goes(["ListChangedComputerDocuments"])
    listing = offered("rolodex_reading")["ListChangedComputerDocuments"]
    changed = listing["description"]

    assert said_words("heard", "mac_files") == "heard in your files on your computers"
    assert "calendar, CRM, Slack and the documents on the user's computers." in kept
    assert "Slack and Mac" not in kept
    assert "the source tools (the documents on the user's computers)" in reading
    assert "the user's Mac" not in reading
    assert "(switched on for their computers)" in changed
    assert "their Mac" not in changed
    assert "engine" in listing["parameters"]["properties"]["machineId"]["description"]


def test_on_a_mac_alone_listing_changed_documents_takes_no_machine_id() -> None:
    listing = offered("rolodex_reading")["ListChangedComputerDocuments"]

    assert "machineId" not in listing["parameters"]["properties"]
