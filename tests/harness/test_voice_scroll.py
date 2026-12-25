"""Only a direct voice instruction and one observable vertical scrollbar qualify."""

import pytest

from atlas.harness.named_controls import scroll
from atlas.harness.voice_scroll import position
from atlas.store.sessions import JsonObject


@pytest.mark.parametrize(
    "words",
    [
        "Don't scroll down.",
        "Should I scroll up?",
        "Type scroll down",
        "Scroll down in Preview.",
        "Scroll up and then down",
        "Scroll down. Press the Continue button.",
        "Scroll down 10 pages",
        "Scroll left",
        "Scroll down a lot",
    ],
)
def test_no_direct_scroll_for_quoted_or_compound_requests(words: str) -> None:
    assert scroll(words) is None


def test_scroll_rejects_private_context() -> None:
    request = scroll(" PLEASE   SCROLL   up a little? ")
    assert request and (request.direction, request.amount) == ("up", 1)
    assert request.matches("Paper", "Practice")
    # What a document is called says nothing about scrolling it.
    assert request.matches("Paper", "Payment terms and conditions")
    assert not request.matches("Private", "Practice")


# Practice on the Mac. AppWindow rounds each canvas coordinate independently.
WINDOW: JsonObject = {
    "front_scroll_supported": True,
    "window": {"width": 568.0, "height": 452.0},
    "scale": 1.7699115044247788,
}
AREA: JsonObject = {
    "role": "AXScrollArea",
    "id": 6,
    "parent": 0,
    "frame": {"x": 60, "y": 430, "width": 885, "height": 313},
}
TRACK = {"x": 912, "y": 430, "width": 34, "height": 313}
BAR: JsonObject = {
    "role": "AXScrollBar",
    "id": 8,
    "parent": 6,
    "frame": TRACK,
    "enabled": True,
    "settable": True,
    "value": 0.0,
}


def test_practice_track_can_overhang_by_one_rounded_pixel() -> None:
    start = position(WINDOW, [AREA, BAR])
    assert start and start.track.area == 6 and start.track.bar == 8 and start.value == 0


@pytest.mark.parametrize(
    "frame",
    [
        {**TRACK, "x": 913},
        {**TRACK, "x": 58},
        {**TRACK, "y": 428},
        {**TRACK, "y": 432},
    ],
)
def test_two_pixels_outside_is_not_rounding(frame: dict[str, int]) -> None:
    assert position(WINDOW, [AREA, {**BAR, "frame": frame}]) is None


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.01, 1.1, False, None, "0.2"])
def test_bar_value_must_be_measurable(value: object) -> None:
    assert position(WINDOW, [AREA, {**BAR, "value": value}]) is None


def test_cocoa_omits_settable_when_an_area_cannot_be_scrolled_directly() -> None:
    readonly = {key: val for key, val in BAR.items() if key != "settable"}
    assert position(WINDOW, [AREA, readonly]) is None


CROSS: JsonObject = {
    **BAR,
    "id": 9,
    "frame": {"x": 60, "y": 709, "width": 852, "height": 34},
    "value": 0.27,
}
VERTICAL: JsonObject = {**BAR, "frame": {**TRACK, "height": 279}}


@pytest.mark.parametrize(
    "change",
    [
        {"id": 8},
        {"id": 6},
        {"parent": 0},
        {"frame": None},
        {"frame": {"x": 60, "y": 709, "width": 32, "height": 32}},
        {"frame": {"x": 60, "y": 709, "width": 12, "height": 32}},
        {"frame": {"x": 35, "y": 709, "width": 852, "height": 34}},
        {"frame": {"x": 60, "y": 750, "width": 852, "height": 34}},
        {"value": "unknown"},
        {"value": float("nan")},
        {"value": True},
    ],
)
def test_unclear_second_bar_blocks_both_axes(change: JsonObject) -> None:
    assert position(WINDOW, [AREA, VERTICAL, {**CROSS, **change}]) is None


def test_one_vertical_bar_with_an_observable_horizontal_sibling() -> None:
    initial = position(WINDOW, [AREA, CROSS, VERTICAL])
    assert initial and initial.track.area == 6 and initial.track.bar == 8 and initial.value == 0
    assert position(WINDOW, [AREA, VERTICAL, CROSS]) == initial
    assert position(WINDOW, [AREA, CROSS]) is None
    assert position(WINDOW, [AREA, VERTICAL, CROSS, {**CROSS, "id": 10}]) is None
    assert position(WINDOW, [AREA, VERTICAL, CROSS, {"id": 9, "role": "AXText"}]) is None
    for change in ({"id": 10}, {"value": 0.43}):
        revised = position(WINDOW, [AREA, VERTICAL, {**CROSS, **change}])
        assert revised and revised.track != initial.track


def _pane(key: int, x: int, width: int, value: float = 0.5, parent: int = 0) -> list[JsonObject]:
    """A scroll area and its bar, which has the next id."""
    area = {"x": x, "y": 40, "width": width, "height": 700}
    return [
        {**AREA, "id": key, "parent": parent, "frame": area},
        {
            **BAR,
            "id": key + 1,
            "parent": key,
            "frame": {**area, "x": x + width - 16, "width": 16},
            "value": value,
        },
    ]


SIDE, PAGE = _pane(20, 0, 200), _pane(30, 200, 700)
ROW: JsonObject = {"role": "AXRow", "id": 50, "parent": 20}


def _area(elements: list[JsonObject], **output: object) -> int | None:
    found = position({**WINDOW, **output}, elements)
    return found.track.area if found else None


def test_the_page_beside_a_sidebar_scrolls_unless_the_focus_is_in_the_sidebar() -> None:
    both = [*SIDE, *PAGE, ROW]
    assert _area(both) == 30
    assert _area(both, focused=50) == 20
    assert _area(both, focused=31) == 30
    # A focus outside any scroll area, or one the tree doesn't list, says nothing.
    assert _area([*both, {"role": "AXButton", "id": 60, "parent": 0}], focused=60) == 30
    assert _area(both, focused=999) == 30


def test_two_panes_of_a_similar_size_are_a_guess() -> None:
    left, right = _pane(20, 0, 440), _pane(30, 440, 460)
    assert _area([*left, *right]) is None
    assert _area([*left, *right], focused=30) == 30


def test_the_main_pane_is_never_swapped_for_a_smaller_one_that_can_be_measured() -> None:
    page, bar = PAGE
    assert _area([*SIDE, page, {**bar, "enabled": False}]) is None
    assert _area([*SIDE, page]) is None


def test_the_focus_inside_a_box_that_cannot_scroll_means_the_area_around_it() -> None:
    box = {
        **AREA,
        "id": 40,
        "parent": 30,
        "frame": {"x": 300, "y": 100, "width": 200, "height": 90},
    }
    assert _area([*SIDE, *PAGE, box], focused=40) == 30


def test_a_parent_loop_ends() -> None:
    loop: list[JsonObject] = [
        {"role": "AXGroup", "id": 70, "parent": 71},
        {"role": "AXGroup", "id": 71, "parent": 70},
    ]
    assert _area([*SIDE, *PAGE, *loop], focused=70) == 30


def test_the_scrolled_area_is_found_again_wherever_the_focus_went() -> None:
    after = [*SIDE, *PAGE, ROW]
    again = position({**WINDOW, "focused": 50}, after, area=30)
    assert again and again.track.area == 30
    assert position(WINDOW, after, area=31) is None
