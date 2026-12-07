"""How a test waits: for a condition (`until`, failing only after `HANG_GUARD`), and through a
quiet stretch (`quiet_for`)."""

import inspect
import os
import time
from collections.abc import Callable
from typing import Any

HANG_GUARD = 120.0
"""The seconds a test waits for anything before calling it a hang. Far above the normal case, so a
machine busy with parallel suites never fails a wait (2026-11-08: waits of 5 to 10 s failed four
tests that way); `tests/test_waits_fail_only_on_a_hang.py` holds every test's waits to it. A test
about time itself moves the engine's clock instead (`tests/fakes/clock.py`)."""

HOLD_GIVES_UP = 2 * HANG_GUARD
"""The seconds an unreleased hold (`tests/fakes/holds.py`) keeps its work waiting before letting it
go on. Past `HANG_GUARD`, so the test's own wait for what the held work does fails first and names
it: a lease `move_clock` waits to see renewed, say, rather than the hold."""


def until(check: Callable[[], Any]) -> Any:
    """What `check` found once it finds something; fails after `HANG_GUARD`, naming `check`."""
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline, f"waited {HANG_GUARD:.0f} s for {_named(check)}"
        time.sleep(0.05)
    return found


def _named(check: Callable[[], Any]) -> str:
    """A lambda's source, or a function's name, and where it is."""
    code = getattr(check, "__code__", None)
    if code is None:
        return repr(check)
    where = f"{os.path.relpath(code.co_filename)}:{code.co_firstlineno}"
    if check.__name__ != "<lambda>":
        return f"{check.__qualname__} ({where})"
    try:
        return f"{' '.join(inspect.getsource(check).split())} ({where})"
    except OSError:
        return f"a lambda ({where})"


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
