"""How a test waits: for a condition (`until`, failing only after `HANG_GUARD`), and through a
quiet stretch (`quiet_for`). Every test's deadline, timeout and polling budget is `HANG_GUARD`
(`tests/test_waits_fail_only_on_a_hang.py`)."""

import time
from collections.abc import Callable
from typing import Any

HANG_GUARD = 120.0
"""The seconds a test waits for anything before calling it a hang. Far above the normal case, so a
machine busy with parallel suites never fails a wait (2026-11-08: waits of 5 to 10 s failed four
tests that way); `tests/test_waits_fail_only_on_a_hang.py` holds every test's waits to it. A test
about time itself moves the engine's clock instead (`tests/fakes/clock.py`)."""


def until(check: Callable[[], Any]) -> Any:
    """What `check` found once it finds something; fails after `HANG_GUARD`."""
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return found


def quiet_for(seconds: float, check: Callable[[], Any]) -> bool:
    """Whether `check` found nothing through `seconds` of real time, for a test to assert that
    something doesn't happen. The one short real-time wait, and never a wait for something to
    happen: that waits `until` it does."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return False
        time.sleep(0.05)
    return True
