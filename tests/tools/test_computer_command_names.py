"""The Commands tools run on a Mac and on a Windows PC alike, so their names say computer: with
RunMacCommand in its tool list, the model told a Windows user "your Mac". Their old names still
reach them wherever one is kept: a past chat's call, a card, an Auto Review rule, a call through
CallDynamicTool naming the "mac" namespace they were in."""

import json
from contextlib import closing

import pytest

from atlas import files_computer
from atlas.api.expired_cards import on_the_mac
from atlas.api.held_policies import computer_of
from atlas.store import devices
from atlas.store.approvals import create_card
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.tool_names import current_name, old_names
from atlas.tools.discovery import named_call
from atlas.tools.registry import definitions, namespace_of
from tests.harness.run_kinds import prompt_of

COMMANDS = ("RunComputerCommand", "CheckComputerCommand", "StopComputerCommand")
OLD = {
    "RunComputerCommand": ("RunMacCommand", "mac_shell"),
    "CheckComputerCommand": ("CheckMacCommand", "mac_shell_check"),
    "StopComputerCommand": ("StopMacCommand", "mac_shell_stop"),
}


@pytest.mark.parametrize(("platform", "computer"), [("macos", "Mac"), ("windows", "PC")])
def test_a_chat_beside_a_mac_or_a_pc_is_given_the_commands_tools_by_their_computer_names(
    platform: str, computer: str
) -> None:
    files_computer.engine_reads_on(
        "linux",
        beside_a_mac=platform == "macos",
        mac_commands=platform == "macos",
        beside_a_windows_app=platform == "windows",
    )
    with closing(connect()) as database:
        devices.seen(
            database,
            f"{platform}-1",
            name=f"Rowan's {computer}",
            platform=platform,
            connectors=["mac_commands"],
            now=0,
        )
        prompt_of(database, "commands", trigger="chat", toolset="chat")
        session = database.execute("SELECT id FROM sessions").fetchone()[0]
        offered = [*frozen_tools(database, session), *frozen_tool_catalog(database, session)]
        names = {tool["name"] for tool in offered}

    assert set(COMMANDS) <= names
    assert {name for name in names if "MacCommand" in name} == set()


def test_the_commands_tools_say_computer_never_mac_in_their_names_or_namespace() -> None:
    commands = [tool for tool in definitions("chat") if tool["name"] in COMMANDS]

    assert sorted(tool["name"] for tool in commands) == sorted(COMMANDS)
    assert "MacCommand" not in json.dumps(commands)
    assert {namespace_of(name) for name in COMMANDS} == {"computer"}


@pytest.mark.parametrize("tool", COMMANDS)
def test_an_old_commands_name_is_the_tool_now(tool: str) -> None:
    assert {current_name(old) for old in OLD[tool]} == {tool}
    assert set(OLD[tool]) <= set(old_names(tool))


def test_a_card_held_by_the_old_name_reads_and_acts_as_the_computers_command() -> None:
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'deepseek-chat', 1.0, 1.0)"
        )
        card = create_card(
            database,
            session_id="s1",
            tool_call_id="call-1",
            connection_id=None,
            account="Rowan's PC",
            kind="tool.action",
            payload={
                "tool": "RunMacCommand",
                "arguments": {"command": "npm test"},
                "device_id": "pc-1",
            },
            summary="npm test",
            now=1.0,
        )

    assert card.payload["tool"] == "RunComputerCommand"
    assert computer_of(card) == "pc-1"
    assert on_the_mac(card)


def test_a_call_through_call_dynamic_tool_naming_the_mac_namespace_reaches_it() -> None:
    call = named_call(
        {"namespace": "mac", "toolName": "RunComputerCommand", "arguments": {"command": "ls"}}
    )

    assert not isinstance(call, str)
    assert (call.name, call.namespace) == ("RunComputerCommand", None)


def test_run_computer_command_names_the_shell_it_runs_in_on_linux_too() -> None:
    said = next(tool for tool in definitions("chat") if tool["name"] == "RunComputerCommand")

    assert "zsh with their own environment, tools and sign-ins on a Mac" in said["description"]
    assert "their own shell (bash unless they chose another) on Linux" in said["description"]
