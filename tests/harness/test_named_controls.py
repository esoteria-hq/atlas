"""Only unambiguous single-control instructions qualify for direct voice handling."""

import pytest

from atlas.harness.named_controls import Pair, binary, find, pair, parse
from atlas.store.sessions import JsonObject


@pytest.mark.parametrize(
    ("words", "role", "desired"),
    [
        ("Could you please check the Dark theme check box?", "AXCheckBox", 1),
        ("Uncheck the Dark theme checkbox.", "AXCheckBox", 0),
        ("Clear the Dark theme checkbox.", "AXCheckBox", 0),
        ("Turn off the Dark theme check box.", "AXCheckBox", 0),
        ("Turn on the Dark theme checkbox.", "AXCheckBox", 1),
        ("Toggle the Dark theme switch", "AXSwitch", None),
        ("Turn off the Dark theme switch", "AXSwitch", 0),
        ("Turn on the Dark theme switch", "AXSwitch", 1),
        ("Select the Dark theme radio button", "AXRadioButton", 1),
        ("Press the Dark theme button", "AXButton", None),
        ("Click on the Dark theme button", "AXButton", None),
    ],
)
def test_single_control(words: str, role: str, desired: int | None) -> None:
    control = parse(words)
    assert control and control.matches("View", "Appearance")
    assert (control.label, control.role, control.desired) == ("Dark theme", role, desired)


@pytest.mark.parametrize(
    "words",
    [
        "Is the Filter checkbox checked?",
        "Do not check the Filter checkbox.",
        "And check the Filter checkbox.",
        "Clear the Filter button.",
        "Turn off the Filter button.",
        "Turn on the Allow access checkbox.",
        "Check on the Filter checkbox.",
        "Check the Filter checkbox and then select the Visible checkbox.",
        "Uncheck the Filter checkbox and confirm that it is checked.",
        "Press the Filter button in Another App",
        "Select the Filter switch.",
        "Press the Send button",
        "Check the Allow access checkbox",
        "Press the Payment button",
        "Check the Filter and Private checkbox",
    ],
)
def test_never_direct(words: str) -> None:
    control = parse(words)
    assert not control or not control.matches("View", "Appearance")


def test_private_window_and_misleading_description() -> None:
    control = parse("Click the Visible button")
    assert control and not control.matches("View", "Billing")
    assert not control.matches("View", "Payment")
    item: JsonObject = {
        "enabled": True,
        "id": 2,
        "role": "AXButton",
        "title": "Visible",
        "description": "Send payment",
    }
    assert find([item], control) is None
    item["description"] = "Visible"
    assert find([item], control) == item
    assert find([item, {"id": 2, "role": "AXTextField"}], control) is None


def test_a_documents_name_only_holds_a_button() -> None:
    box, button = parse("Check the Dark theme checkbox"), parse("Press the Next button")
    assert box and button
    for title in ("Terms and conditions", "Order of service", "Tom and Ann"):
        assert box.matches("View", title) and not button.matches("View", title)
    assert not box.matches("View", "Password settings")


@pytest.mark.parametrize("value", [None, "2", "0.0", False, True, 2.0, -1, "Off"])
def test_unknown_never_means_unchecked(value: object) -> None:
    assert binary(value) is None


@pytest.mark.parametrize("join", [", then ", " and then ", ". Then ", " and "])
def test_two_explicit_changes_in_one_window(join: str) -> None:
    target = pair("Check the Dark theme check box" + join + "turn off the Music switch in Paper.")
    assert isinstance(target, Pair)
    assert target.matches("Paper", "View") and not target.matches("Mail", "View")
    assert not target.matches("Paper", "Private")
    assert (target.first.label, target.first.desired) == ("Dark theme", 1)
    assert (target.second.label, target.second.desired) == ("Music", 0)


@pytest.mark.parametrize(
    "words",
    [
        "Check the A checkbox then uncheck the a checkbox",
        "Turn on A switch and check B checkbox",
        "Do not check A checkbox then turn on B checkbox",
        "Check A checkbox and then don't turn on B switch",
        "Check A checkbox and then turn on Allow access switch",
        "Check A checkbox then turn on B switch and then turn off C switch",
        "Toggle A checkbox then uncheck B checkbox",
        "Select A checkbox and then select B checkbox",
        "Check A checkbox and then press Next button",
        "Check A checkbox then and check B checkbox",
        "Check the A checkbox and on check the B checkbox",
    ],
)
def test_unsafe_pairs_stop_without_a_model(words: str) -> None:
    assert isinstance(pair(words), str)


@pytest.mark.parametrize(
    "words",
    [
        "Check the Music checkbox and confirm it is checked.",
        "What do the Music checkbox and theme switch do?",
    ],
)
def test_pair_leaves_other_requests_alone(words: str) -> None:
    assert pair(words) is None
