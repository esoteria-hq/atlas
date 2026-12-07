"""The desktop hears where Atlas browses, on `screen.state` for a chat and on `browser.health`
with none: Atlas's Chrome, nowhere, or its cloud computer, which the wire leaves unsaid."""

from collections.abc import Callable

import pytest

from atlas.api.computer_updates import computer_update
from atlas.api.contracts.computer import ComputerState
from atlas.integrations.cloud_computer_types import ComputerUpdate
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.rpc import Rpc


def _nothing_named() -> None:
    pass


@pytest.mark.parametrize(
    ("named", "heard"),
    [
        (_nothing_named, "none"),
        (name_atlas_chrome, "atlas_chrome"),
        (name_cloud_computer, None),
    ],
)
def test_the_desktop_hears_where_atlas_browses(
    rpc: Rpc, named: Callable[[], None], heard: str | None
) -> None:
    named()

    assert rpc.call("screen.state", {"session_id": "a-chat"}).get("browser") == heard
    assert rpc.call("browser.health").get("browser") == heard


@pytest.mark.parametrize(
    ("state", "on_atlas_chrome", "on_a_cloud_computer"),
    [
        ("ready", "Using Atlas's browser", "Using the cloud computer"),
        ("waiting_for_turn", "Waiting for Atlas's browser…", "Waiting for the cloud computer…"),
        (
            "rep_has_control",
            "You have Atlas's browser. Atlas waits until you press Hand back.",
            "You have the cloud computer",
        ),
    ],
)
def test_an_update_says_where_atlas_browses_by_its_name(
    state: ComputerState, on_atlas_chrome: str, on_a_cloud_computer: str
) -> None:
    name_atlas_chrome()
    assert computer_update(ComputerUpdate(state=state)).text == on_atlas_chrome

    name_cloud_computer()
    assert computer_update(ComputerUpdate(state=state)).text == on_a_cloud_computer
