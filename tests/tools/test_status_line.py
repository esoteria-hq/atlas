"""Every tool step fills the Status line with a phrase for its kind of work, never a tool's name
(`status_line`)."""

from typing import cast, get_args

import pytest

from atlas import files_computer
from atlas.tools.registry import (
    STATUS_PHRASES,
    Namespace,
    StatusKind,
    names_a_tool,
    pace_of,
    status_kind,
)
from atlas.tools.status_line import kind_of_namespace
from atlas.tools.step_words import step_words


def test_the_phrases_are_third_person_and_never_a_tool_name() -> None:
    for phrases in STATUS_PHRASES.values():
        for phrase in phrases:
            assert phrase.startswith("is ") and not names_a_tool(phrase), phrase


def test_kinds_of_work_read_as_the_user_would_say_them() -> None:
    def phrases_of(name: str) -> tuple[str, ...]:
        kind = status_kind(name)
        assert kind is not None
        return STATUS_PHRASES[kind]

    assert phrases_of("WebSearch") == ("is digging around",)
    assert phrases_of("WebFetch") == ("is doing some reading",)
    assert phrases_of("SearchEmailThreads") == ("is looking through your mail",)
    assert phrases_of("ListCalendarEvents") == ("is checking your calendar",)
    assert phrases_of("SearchRolodex") == ("is looking up who that is",)
    assert phrases_of("Task") == phrases_of("CheckSubagent") == ("is waiting on results",)
    assert phrases_of("Shell") == ("is running a few commands",)
    assert phrases_of("CodingAgent") == ("is coding",)
    assert phrases_of("ClickElement") == phrases_of("Screenshot") == ("is on its cloud computer",)
    assert "is getting it done" in phrases_of("TodoWrite")
    assert phrases_of("SendToUser") == phrases_of("ReactToMessage") == ()


def test_a_hand_off_to_a_helper_on_the_cloud_computer_reads_as_work_on_it() -> None:
    on_it = status_kind("Task", {"subagent_type": "computerUse", "prompt": "Open Acme's pricing"})
    assert on_it is not None and STATUS_PHRASES[on_it] == ("is on its cloud computer",)
    assert on_it == status_kind("ClickElement")
    other = status_kind("Task", {"subagent_type": "executor", "prompt": "Research Acme"})
    assert other is not None and STATUS_PHRASES[other] == ("is waiting on results",)


def test_a_tool_nothing_registered_has_no_kind() -> None:
    assert status_kind("notion__search") is None


def test_work_on_the_users_mac_names_the_mac_and_commands_name_no_computer() -> None:
    def phrases_of(name: str, args: dict[str, str] | None = None) -> tuple[str, ...]:
        kind = status_kind(name, args)
        assert kind is not None
        return STATUS_PHRASES[kind]

    files_computer.engine_reads_on(None)
    assert phrases_of("SearchComputerFiles", {"query": "renewal"}) == ("is working on your Mac",)
    assert phrases_of("ListComputerFolder", {"path": "~/Documents"}) == ("is working on your Mac",)
    assert (
        phrases_of("ListComputerApps") == phrases_of("MacReadNotes") == ("is working on your Mac",)
    )
    # Commands run on a Mac or a Windows PC alike.
    assert (
        phrases_of("RunComputerCommand")
        == phrases_of("CheckComputerCommand")
        == ("is running a few commands",)
    )


def test_obsidian_names_no_computer_as_it_runs_on_a_windows_pc_too() -> None:
    obsidian = ("SearchObsidian", "ReadObsidianNote", "EditObsidianNote")
    for name in obsidian:
        kind = status_kind(name, {"machineId": "pc-1", "vault_id": "work"})
        assert kind is not None
        assert STATUS_PHRASES[kind] == ("is working in Obsidian",), name


def test_files_on_the_computer_atlas_runs_on_name_that_computer() -> None:
    files_computer.engine_reads_on("linux")
    try:
        assert phrases_of_search() == ("is working on your computer",)
        files_computer.engine_reads_on("linux", beside_a_mac=True)
        assert phrases_of_search() == ("is working on your computers",)
        assert phrases_of_search(files_computer.ENGINE_MACHINE_ID) == (
            "is working on your computer",
        )
    finally:
        files_computer.engine_reads_on(None)


def phrases_of_search(machine_id: str | None = None) -> tuple[str, ...]:
    args = {"query": "renewal", **({"machineId": machine_id} if machine_id else {})}
    kind = status_kind("SearchComputerFiles", args)
    assert kind is not None
    return STATUS_PHRASES[kind]


def test_a_step_in_an_app_on_the_users_mac_says_mac() -> None:
    # Commands also runs on a Windows PC, so its step names no Mac.
    assert step_words("ListComputerApps", {}).doing == "Checking the apps open on your Mac"
    assert (
        step_words("CheckComputerAppPermissions", {}).doing
        == "Checking what your Mac lets Atlas do"
    )
    assert (
        step_words("RunComputerCommand", {"command": "ls"}).doing
        == "Running a command on your computer"
    )


@pytest.mark.parametrize(
    ("platform", "beside_a_mac", "computer"),
    [("windows", False, "PC"), (None, False, "PC"), ("windows", True, "computer")],
    ids=["a PC's own engine", "the server beside only a PC", "a PC and a Mac"],
)
def test_a_step_in_an_app_on_a_windows_pc_names_the_pc(
    platform: str | None, beside_a_mac: bool, computer: str
) -> None:
    files_computer.engine_reads_on(platform, beside_a_mac=beside_a_mac, beside_a_windows_app=True)
    try:
        assert (
            step_words("ListComputerApps", {}).doing == f"Checking the apps open on your {computer}"
        )
        assert step_words("ClickInComputerApp", {"pid": 7}).doing == (
            f"Clicking in an app on your {computer}"
        )
        kind = status_kind("ClickInComputerApp", {"pid": 7})
        assert kind is not None
        assert STATUS_PHRASES[kind] == (f"is working on your {computer}",)
    finally:
        files_computer.engine_reads_on(None)


def test_pace_of_separates_thinking_generic_and_specific_kinds() -> None:
    assert pace_of("thinking") == "thinking"
    assert pace_of("working") == "generic"
    for kind in STATUS_PHRASES:
        if kind not in {"thinking", "working"}:
            assert pace_of(kind) == "immediate", kind


def test_only_atlas_namespace_falls_back_to_generic_working() -> None:
    assert kind_of_namespace("atlas") == "working"
    expected: dict[Namespace, StatusKind] = {
        "notion": "notion",
        "linear": "linear",
        "figma": "figma",
        "github": "github",
        "google": "google",
        "microsoft": "microsoft",
        "instantly": "outreach",
        "finance": "finance",
        "apps": "apps",
    }
    for namespace, kind in expected.items():
        assert kind_of_namespace(namespace) == kind
        assert STATUS_PHRASES[kind]
    all_namespaces = cast(tuple[Namespace, ...], get_args(Namespace.__value__))
    for namespace in all_namespaces:
        if namespace != "atlas":
            assert kind_of_namespace(namespace) != "working", namespace


def test_names_a_tool_spots_registered_tool_names_and_ignores_plain_words() -> None:
    assert names_a_tool("is running WebSearch now")
    assert not names_a_tool("is checking Acme's renewal thread")
