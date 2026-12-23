"""Only the newest successful look at the current display authorizes a pointer target."""

from datetime import timedelta

import pytest

from atlas.devices.screen_leases import ScreenLeases, StartScreenLease
from tests.fakes.clock import MovableClock

DISPLAY = {"x": -1920.0, "y": 100.0, "width": 1920.0, "height": 1080.0}
MASK = {"x": -480.0, "y": 960.0, "width": 400.0, "height": 200.0}


def _start(tracker: ScreenLeases) -> None:
    tracker.start(StartScreenLease("lease", "task", "device", "Mac", "macos", 600))


def test_newer_picture_wins_even_when_vision_replies_out_of_order(clock: MovableClock) -> None:
    tracker = ScreenLeases(clock)
    _start(tracker)
    lease = tracker.active_for_task("task")
    assert lease
    first = lease.begin_capture(clock().timestamp())
    second = lease.begin_capture(clock().timestamp())
    assert lease.record_observation(second, "new", DISPLAY, [MASK])
    assert not lease.record_observation(first, "old", DISPLAY, [])
    assert not lease.visible_point(-400, 1000)
    assert not tracker.is_observation_fresh("task", "lease", "old")
    assert tracker.is_observation_fresh("task", "lease", "new", consume=True)
    assert not lease.visible_point(-1000, 250)


def test_time_waiting_for_the_device_counts_toward_freshness(clock: MovableClock) -> None:
    tracker = ScreenLeases(clock)
    _start(tracker)
    lease = tracker.active_for_task("task")
    assert lease
    capture = lease.begin_capture(clock().timestamp())
    clock.now += timedelta(seconds=15)
    assert lease.record_observation(capture, "frame", DISPLAY, [])
    assert tracker.is_observation_fresh("task", "lease", "frame", max_age_s=20)
    clock.now += timedelta(seconds=6)
    assert not tracker.is_observation_fresh("task", "lease", "frame", max_age_s=20)


@pytest.mark.parametrize(
    ("x", "y", "visible"),
    [
        (-1920, 100, True),
        (-1920.25, 100, False),
        (-1919.75, 99.75, False),
        (-0.25, 1179.75, True),
        (0, 1179.75, False),
        (-0.25, 1180, False),
        (-480, 960, False),
        (-480.25, 960, True),
        (-80.25, 1159.75, False),
        (-80, 1159.75, True),
        (-80.25, 1160, True),
        (float("nan"), 999, False),
        (float("inf"), 999, False),
    ],
)
def test_display_and_masks_use_half_open_global_bounds(
    clock: MovableClock, x: float, y: float, visible: bool
) -> None:
    tracker = ScreenLeases(clock)
    _start(tracker)
    lease = tracker.active_for_task("task")
    assert lease
    capture = lease.begin_capture(clock().timestamp())
    assert lease.record_observation(capture, "frame", DISPLAY, [MASK])
    assert lease.visible_point(x, y) == visible
