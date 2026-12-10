"""The Apps tools drive an app on a Mac and on a Windows PC alike, so their names say computer:
with ListMacApps and ClickInMacApp in its tool list, the model told a Windows user "your Mac".
Their old names still reach them wherever one is kept: a past chat's call, a card, a floor or an
Auto Review rule, a call through CallDynamicTool naming the "mac" namespace they were in."""

import json
from contextlib import closing

import pytest

from atlas import files_computer
from atlas.store import devices
from atlas.store.approvals import create_card
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tools
from atlas.tool_names import current_name, old_names
from atlas.tools.action_decision.floor import app_input_clear
from atlas.tools.discovery import named_call
from atlas.tools.registry import definitions, namespace_of
from tests.harness.run_kinds import prompt_of

OLD = {
    "ListComputerApps": ("ListMacApps", "mac_app_list"),
    "FindComputerApp": ("FindMacApp", "mac_app_resolve"),
    "CheckComputerAppPermissions": ("CheckMacAppPermissions", "mac_app_permissions"),
    "ReadComputerAppState": ("ReadMacAppState", "mac_app_state"),
    "LookAtComputerApp": ("LookAtMacApp", "mac_app_screenshot"),
    "ClickInComputerApp": ("ClickInMacApp", "mac_app_click"),
    "DragInComputerApp": ("DragInMacApp", "mac_app_drag"),
    "HoverInComputerApp": ("HoverInMacApp", "mac_app_move"),
    "ScrollInComputerApp": ("ScrollInMacApp", "mac_app_scroll"),
    "PressKeyInComputerApp": ("PressKeyInMacApp", "mac_app_key"),
    "TypeInComputerApp": ("TypeInMacApp", "mac_app_type"),
    "SetComputerAppValue": ("SetMacAppValue", "mac_app_set_value"),
    "PerformComputerAppAction": ("PerformMacAppAction", "mac_app_action"),
    "WaitForComputerApp": ("WaitForMacApp", "mac_app_wait"),
}
APPS = tuple(OLD)


@pytest.mark.parametrize(
    ("platform", "computer"), [("macos", "Mac"), ("windows", "PC"), ("linux", "computer")]
)
def test_the_subagent_beside_a_mac_or_a_pc_is_given_the_apps_tools_by_their_computer_names(
    platform: str, computer: str
) -> None:
    files_computer.set_computers(
        files_computer.FilesComputers(
            engine="linux",
            mac=platform == "macos",
            commands=False,
            windows_app=platform == "windows",
            linux_app=platform == "linux",
        )
    )
    with closing(connect()) as database:
        devices.seen(
            database,
            f"{platform}-1",
            name=f"Rowan's {computer}",
            platform=platform,
            connectors=["mac_apps"],
            now=0,
        )
        prompt, tools = prompt_of(
            database,
            "apps",
            trigger="job",
            toolset="child",
            subagent_type="userComputerUse",
        )
        session = database.execute("SELECT id FROM sessions").fetchone()[0]
        offered = frozen_tools(database, session)

    assert set(APPS) <= tools
    assert {name for name in tools if "MacApp" in name} == set()
    assert {tool["name"] for tool in offered} >= set(APPS)
    assert "MacApp" not in prompt
    assert "Mac app tools" not in prompt


def test_the_apps_tools_say_computer_never_mac_in_their_names_or_namespace() -> None:
    apps = [tool for tool in definitions("child") if tool["name"] in APPS]

    assert sorted(tool["name"] for tool in apps) == sorted(APPS)
    assert "MacApp" not in json.dumps(apps)
    assert {namespace_of(name) for name in APPS} == {"computer"}


@pytest.mark.parametrize("tool", APPS)
def test_an_old_apps_name_is_the_tool_now(tool: str) -> None:
    assert {current_name(old) for old in OLD[tool]} == {tool}
    assert set(OLD[tool]) <= set(old_names(tool))


def test_a_card_held_by_the_old_name_reads_as_the_computers_app_tool() -> None:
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
            kind="auto_review.action",
            payload={
                "tool": "ClickInMacApp",
                "arguments": {"pid": 412, "element": 5, "snapshot": "s1"},
            },
            summary="Click Send in Notes",
            now=1.0,
        )

    assert card.payload["tool"] == "ClickInComputerApp"


@pytest.mark.parametrize("name", ["PressKeyInComputerApp", "PressKeyInMacApp", "mac_app_key"])
def test_the_floor_holds_a_key_that_deletes_for_good_by_any_of_its_names(name: str) -> None:
    assert not app_input_clear(name, {"pid": 412, "key": "cmd+shift+delete"}, None)
    assert app_input_clear(name, {"pid": 412, "key": "return"}, None)


@pytest.mark.parametrize("name", ["DragInComputerApp", "DragInMacApp"])
def test_the_floor_holds_every_drag_by_any_of_its_names(name: str) -> None:
    assert not app_input_clear(name, {"pid": 412, "start_x": 1, "start_y": 1}, None)


def test_a_call_through_call_dynamic_tool_naming_the_mac_namespace_reaches_it() -> None:
    call = named_call({"namespace": "mac", "toolName": "ListComputerApps", "arguments": {}})

    assert not isinstance(call, str)
    assert (call.name, call.namespace) == ("ListComputerApps", None)
