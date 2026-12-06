"""App inputs retain the fixed floor when their target is unknown or deletes permanently."""

import pytest

from atlas.tool_names import old_names
from atlas.tools.action_decision.floor import app_input_clear
from atlas.tools.auto_review_calls import works_the_users_computer
from atlas.tools.registry import tools_where
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER


@pytest.mark.parametrize("name", ["ClickInComputerApp", "PerformComputerAppAction"])
def test_an_unknown_app_target_keeps_its_card(name: str) -> None:
    assert not app_input_clear(name, {"pid": 412, "x": 300, "y": 120}, None)


@pytest.mark.parametrize("key", ["Shift+ForwardDelete", "shift+forward_delete"])
def test_windows_permanent_delete_keeps_its_card(key: str) -> None:
    assert not app_input_clear("PressKeyInComputerApp", {"pid": 412, "key": key}, None)


def test_a_known_ordinary_control_can_still_be_reviewed_without_a_fixed_card() -> None:
    assert app_input_clear(
        "ClickInComputerApp",
        {"pid": 412, "element": 6, "snapshot": "s1"},
        {"title": "Open Acme note", "role": "AXButton"},
    )


def test_an_unnamed_control_keeps_its_card() -> None:
    assert not app_input_clear(
        "ClickInComputerApp", {"pid": 412, "element": 6, "snapshot": "s1"}, {"role": "AXButton"}
    )


def test_a_coordinate_only_drag_keeps_its_card() -> None:
    assert not app_input_clear(
        "DragInComputerApp",
        {"pid": 412, "start_x": 100, "start_y": 100, "end_x": 300, "end_y": 120},
        None,
    )


def test_setting_an_access_control_keeps_its_card() -> None:
    assert not app_input_clear(
        "SetComputerAppValue",
        {"pid": 412, "element": 7, "snapshot": "s1", "value": 1},
        {"title": "Grant access", "role": "AXCheckBox", "settable": True},
    )


def test_setting_an_unresolved_element_keeps_its_card() -> None:
    assert not app_input_clear(
        "SetComputerAppValue", {"pid": 412, "element": 7, "snapshot": "s1", "value": 1}, None
    )


def test_setting_a_known_ordinary_field_is_clear_of_the_fixed_floor() -> None:
    assert app_input_clear(
        "SetComputerAppValue",
        {"pid": 412, "element": 8, "snapshot": "s1", "value": "Acme"},
        {"title": "Note title", "role": "AXTextField", "settable": True},
    )


@pytest.mark.parametrize("name", ["ClickInComputerApp", "mac_app_click"])
def test_a_click_on_send_keeps_its_card_by_the_tools_name_now_or_its_old_one(name: str) -> None:
    send = {"title": "Send", "role": "AXButton"}

    assert not app_input_clear(name, {"pid": 412, "element": 5, "snapshot": "s1"}, send)
    assert works_the_users_computer(name)


def test_every_mac_app_tool_by_any_name_it_had_reaches_the_floor() -> None:
    """Told apart by name, never a prefix: a renamed tool no check knew would skip the floor."""
    for tool in DRIVES_THE_USERS_COMPUTER:
        for name in (tool, *old_names(tool)):
            assert works_the_users_computer(name), name
    inputs = tools_where(lambda tool: tool.effects.users_computer_input)
    assert inputs and inputs < DRIVES_THE_USERS_COMPUTER
